"""dy7.9.20: the agreements source's custody supplier, `workflow.onboarding_custody_supplier`.

It measures every sealed agreement file in the custody storage directory, read only, and writes the one document the
agreements capture producer reads, `custody_listing.json`, atomically, as digests. These tests run the real supplier over a
directory the real sealing path wrote (`agreements.storage.write` under the real keystore) and hold what the design names:
every file measured on every pass with no cache, a file it cannot read refuses the pass and is never skipped, nothing in the
storage directory is ever opened for write or changed, the pass deadline, the size limit, the atomic write, one file left
after concurrent runs, no database, no model, no key, no network and nothing identifying in the output. They are written to
hold when the suite runs as root: each refusal is the code path refusing, never an operating-system permission. Synthetic
bytes only.
"""

import ast
import hashlib
import json
import logging
import os
import stat
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from agreements import storage
from config import runtime
from tests.support import ROOT
from tests.test_agreement_custody import custody_keys
from workflow import onboarding_agreements_capture as agr
from workflow import onboarding_capture as kit
from workflow import onboarding_custody_supplier as supplier
from workflow import onboarding_digests as digests
from workflow import onboarding_receipts as receipts

PDF = b"%PDF-1.7 synthetic signed agreement bytes "


@pytest.fixture
def est(tmp_path, settings, monkeypatch):
    """A custody directory the real sealing path fills, the supplier's own inputs directory and configuration, and the kind
    the supplier declares."""
    settings.CATALYST_AGREEMENT_STORAGE_DIR = str(tmp_path / "custody")
    custody_keys(settings, tmp_path)
    (tmp_path / "custody").mkdir(mode=0o700)
    os.chmod(tmp_path / "custody", 0o700)
    inputs = tmp_path / "inputs"
    inputs.mkdir(mode=0o750)
    os.chmod(inputs, 0o750)
    configuration = tmp_path / "config"
    configuration.mkdir(mode=0o750)
    os.chmod(configuration, 0o750)
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    monkeypatch.setitem(runtime._declared, "kind", supplier.KIND)
    conf = {
        "environment": "test",
        "storage": str(tmp_path / "custody"),
        "inputs": str(inputs),
    }
    path = configuration / "custody.json"
    path.write_text(json.dumps(conf))
    path.chmod(0o640)
    return SimpleNamespace(
        tmp=tmp_path,
        vault=tmp_path / "custody",
        inputs=inputs,
        conf=conf,
        path=path,
        configuration=configuration,
        sealed=[],
    )


def seal(est, count=1, label=""):
    """Seal `count` synthetic documents through the real path; returns their sealed descriptions."""
    made = []
    for n in range(count):
        data = PDF + f"{label}{n}".encode()
        _, _, sealed = storage.write(data)
        made.append(sealed)
    est.sealed += made
    return made


def listing(est):
    return json.loads((est.inputs / supplier.LISTING_FILE).read_text())


def refused(est, code, **changes):
    """The pass ends with `code`, and nothing new or changed is in the inputs directory."""
    before = {p.name: p.read_bytes() for p in est.inputs.iterdir()}
    with pytest.raises(supplier.Refused) as exc:
        supplier.supply({**est.conf, **changes})
    assert exc.value.code == code
    assert {p.name: p.read_bytes() for p in est.inputs.iterdir()} == before
    return exc.value


def state(vault):
    """Every entry of the storage directory: bytes, mode and times (nanoseconds), so any touch shows."""
    return {
        p.name: (
            p.read_bytes(),
            p.stat().st_mode,
            p.stat().st_mtime_ns,
            p.stat().st_ino,
        )
        for p in sorted(vault.iterdir())
    }


# --- the document the producer accepts --------------------------------------------------------------------------------


def test_dy7920_the_supplier_measures_every_sealed_file_and_writes_the_document_the_contract_names(
    est,
):
    made = seal(est, 3)
    counts = supplier.supply(est.conf)
    doc = listing(est)
    assert set(doc) == {
        "version",
        "kind",
        "canary",
        "observed_at",
        "complete",
        "count",
        "files",
    }
    assert doc["version"] == 1 and doc["kind"] == "custody_listing"
    assert doc["canary"] == digests.CUSTODY_CANARY_DIGEST
    assert doc["complete"] is True and doc["count"] == len(doc["files"]) == 3
    assert type(doc["observed_at"]) is int and doc["observed_at"] <= int(time.time())
    assert counts["files"] == 3 and counts["vanished"] == 0
    assert doc["files"] == sorted(doc["files"], key=lambda f: f["key"])
    assert {f["key"]: (f["cipher_sha256"], f["size"]) for f in doc["files"]} == {
        digests.custody_key_digest(s.storage_key): (s.cipher_sha256, s.cipher_size)
        for s in made
    }
    for entry in doc["files"]:
        assert set(entry) == {"key", "cipher_sha256", "size"}


def test_dy7920_the_digest_of_every_file_is_of_its_exact_ciphertext_bytes_and_not_of_the_document(
    est,
):
    (sealed,) = seal(est)
    supplier.supply(est.conf)
    (entry,) = listing(est)["files"]
    raw = (est.vault / sealed.storage_key).read_bytes()
    assert entry["cipher_sha256"] == hashlib.sha256(raw).hexdigest()
    assert entry["size"] == len(raw)
    assert entry["cipher_sha256"] != hashlib.sha256(PDF + b"0").hexdigest()
    assert (
        b"%PDF" not in raw
    )  # sealed: the supplier measured ciphertext, never plaintext


def test_dy7920_the_document_is_what_the_producers_own_reader_accepts_and_names_nothing(
    est,
):
    made = seal(est, 2)
    supplier.supply(est.conf)
    config = {
        "custody_inputs": est.conf["inputs"],
        "custody_inputs_uid": os.geteuid(),
        "capture_uid": os.geteuid() + 1,
    }
    state_ = agr._custody_listing(config, int(time.time()))
    assert state_["files"] == {
        digests.custody_key_digest(s.storage_key): (s.cipher_sha256, s.cipher_size)
        for s in made
    }
    text = (est.inputs / supplier.LISTING_FILE).read_text()
    for s in made:
        assert (
            s.storage_key not in text and s.storage_key.removesuffix(".pdf") not in text
        )
        assert s.key_ref not in text
    assert "pdf" not in text.lower()
    assert str(est.vault) not in text


def test_dy7920_an_empty_directory_is_a_complete_empty_listing(est):
    supplier.supply(est.conf)
    doc = listing(est)
    assert (doc["complete"], doc["count"], doc["files"]) == (True, 0, [])
    config = {
        "custody_inputs": est.conf["inputs"],
        "custody_inputs_uid": os.geteuid(),
    }
    assert agr._custody_listing(config, int(time.time()))["files"] == {}


def test_dy7920_the_supplier_and_the_producer_agree_on_the_names_the_digests_and_the_limit():
    assert supplier.LISTING_FILE == agr.CUSTODY_FILE == "custody_listing.json"
    assert supplier.custody_key_digest is digests.custody_key_digest
    assert supplier.CUSTODY_CANARY_DIGEST == agr.CUSTODY_CANARY_DIGEST
    assert supplier.CUSTODY_KEY is digests.CUSTODY_KEY
    assert digests.CUSTODY_KEY.pattern == storage.KEY.pattern
    assert supplier.INPUT_LIMIT == kit.INPUT_LIMIT == 8 * 1024 * 1024
    assert supplier.PASS_DEADLINE <= 6  # inside the unit's own 12-second start timeout
    assert supplier.LISTING_VERSION == 1
    with pytest.raises(ValueError):
        digests.custody_key_digest("../" + "a" * 32 + ".pdf")
    assert digests.CUSTODY_CANARY_DIGEST == digests.custody_key_digest(
        digests.CUSTODY_CANARY_KEY
    )


def test_dy7920_the_largest_listing_the_supplier_will_write_fits_the_producers_limit():
    entry = {
        "key": "f" * 64,
        "cipher_sha256": "f" * 64,
        "size": 2**40,
    }
    document = supplier.build_document([entry] * supplier.MAX_FILES, 2**33)
    size = len(json.dumps(document, separators=(",", ":"), sort_keys=True).encode())
    assert (
        size < kit.INPUT_LIMIT / 1.5
    )  # room to spare, so a full directory is listed whole


# --- every file, every pass --------------------------------------------------------------------------------------------


def test_dy7920_a_file_altered_without_a_change_in_size_or_time_shows_on_the_next_pass(
    est,
):
    """No cache: every file is hashed every pass, so the modification time and the size are never trusted."""
    (sealed,) = seal(est)
    path = est.vault / sealed.storage_key
    supplier.supply(est.conf)
    first = listing(est)["files"][0]["cipher_sha256"]
    meta = path.stat()
    data = bytearray(path.read_bytes())
    data[-1] ^= 0xFF
    path.write_bytes(bytes(data))
    os.utime(path, ns=(meta.st_atime_ns, meta.st_mtime_ns))
    assert (
        path.stat().st_size == meta.st_size
        and path.stat().st_mtime_ns == meta.st_mtime_ns
    )
    supplier.supply(est.conf)
    assert listing(est)["files"][0]["cipher_sha256"] != first
    assert (
        listing(est)["files"][0]["cipher_sha256"]
        == hashlib.sha256(bytes(data)).hexdigest()
    )


def test_dy7920_a_removed_file_is_gone_from_the_next_listing_and_a_new_one_is_in_it(
    est,
):
    first, second = seal(est, 2)
    supplier.supply(est.conf)
    assert listing(est)["count"] == 2
    os.unlink(est.vault / first.storage_key)
    (third,) = seal(est, 1, "third")
    supplier.supply(est.conf)
    assert {f["key"] for f in listing(est)["files"]} == {
        digests.custody_key_digest(s.storage_key) for s in (second, third)
    }


def test_dy7920_only_a_sealed_files_exact_name_is_measured(est):
    (sealed,) = seal(est)
    for name in (
        "about.txt",
        "notes.pdf",
        "0123456789ABCDEF0123456789ABCDEF.pdf",
        "0123456789abcdef0123456789abcdef.pdf.tmp",
        "0123456789abcdef0123456789abcdef.PDF",
        ".0123456789abcdef0123456789abcdef.pdf",
        "0123456789abcdef0123456789abcde.pdf",
    ):
        (est.vault / name).write_bytes(b"not a sealed file")
    (est.vault / "subdirectory.pdf").mkdir()
    supplier.supply(est.conf)
    assert [f["key"] for f in listing(est)["files"]] == [
        digests.custody_key_digest(sealed.storage_key)
    ]


# --- a file it cannot measure refuses the pass; it is never skipped --------------------------------------------------------


def test_dy7920_a_directory_named_like_a_sealed_file_refuses_the_pass(est):
    seal(est)
    supplier.supply(est.conf)
    before = (est.inputs / supplier.LISTING_FILE).read_bytes()
    (est.vault / ("a" * 32 + ".pdf")).mkdir()
    refused(est, "unreadable_file")
    assert (est.inputs / supplier.LISTING_FILE).read_bytes() == before


def test_dy7920_a_link_named_like_a_sealed_file_is_never_followed_and_refuses_the_pass(
    est,
):
    (sealed,) = seal(est)
    outside = est.tmp / "outside.bin"
    outside.write_bytes(b"a file that is not in the vault")
    os.symlink(outside, est.vault / ("b" * 32 + ".pdf"))
    refused(est, "unreadable_file")
    # A link to a sealed file is the same: the name is not the file.
    os.unlink(est.vault / ("b" * 32 + ".pdf"))
    os.symlink(est.vault / sealed.storage_key, est.vault / ("c" * 32 + ".pdf"))
    refused(est, "unreadable_file")


def test_dy7920_a_special_file_named_like_a_sealed_file_refuses_without_blocking(est):
    seal(est)
    os.mkfifo(est.vault / ("d" * 32 + ".pdf"))
    refused(est, "unreadable_file")


def test_dy7920_a_file_the_open_refuses_is_a_refusal_not_a_skip(est, monkeypatch):
    """The open is refused by the code path (a permission error injected at the open), so it holds as root too."""
    made = seal(est, 2)
    real = os.open

    def deny(path, flags, *args, **kwargs):
        if path == made[1].storage_key:
            raise PermissionError(13, "denied")
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", deny)
    refused(est, "unreadable_file")


def test_dy7920_a_read_that_fails_midway_is_a_refusal(est, monkeypatch):
    seal(est)
    real = os.read

    def fail(fd, count):
        if count == supplier.CHUNK:
            raise OSError(5, "I/O error")
        return real(fd, count)

    monkeypatch.setattr(os, "read", fail)
    refused(est, "unreadable_file")


def test_dy7920_a_file_gone_between_the_listing_and_the_open_is_not_listed_and_is_not_an_error(
    est, monkeypatch
):
    made = seal(est, 2)
    real = os.open

    def vanish(path, flags, *args, **kwargs):
        if path == made[0].storage_key:
            raise FileNotFoundError(2, "gone")
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", vanish)
    counts = supplier.supply(est.conf)
    assert counts["vanished"] == 1 and counts["files"] == 1
    assert [f["key"] for f in listing(est)["files"]] == [
        digests.custody_key_digest(made[1].storage_key)
    ]


def test_dy7920_a_missing_or_linked_storage_directory_refuses(est):
    refused(est, "storage_unavailable", storage=str(est.tmp / "absent"))
    link = est.tmp / "link"
    os.symlink(est.vault, link)
    refused(est, "storage_unavailable", storage=str(link))


# --- bounds ----------------------------------------------------------------------------------------------------------------


def test_dy7920_a_pass_that_runs_out_of_time_writes_nothing(est, monkeypatch):
    seal(est, 2)
    monkeypatch.setattr(supplier, "PASS_DEADLINE", -1)
    refused(est, "deadline_exceeded")
    assert list(est.inputs.iterdir()) == []


def test_dy7920_a_deadline_that_passes_between_two_reads_refuses(est):
    seal(est, 3)
    ticks = iter([0, 0, 0, 100, 100, 100, 100])
    with pytest.raises(supplier.Refused) as exc:
        supplier.measure(str(est.vault), 10, clock=lambda: next(ticks, 100))
    assert exc.value.code == "deadline_exceeded"


def test_dy7920_more_files_than_the_bound_is_refused_not_sampled(est, monkeypatch):
    seal(est, 3)
    monkeypatch.setattr(supplier, "MAX_FILES", 2)
    refused(est, "too_many_files")


def test_dy7920_a_document_over_the_limit_is_refused_and_never_truncated(
    est, monkeypatch
):
    seal(est)
    supplier.supply(est.conf)
    before = (est.inputs / supplier.LISTING_FILE).read_bytes()
    monkeypatch.setattr(supplier, "INPUT_LIMIT", 100)
    refused(est, "listing_too_large")
    assert (est.inputs / supplier.LISTING_FILE).read_bytes() == before


# --- the write -------------------------------------------------------------------------------------------------------------


def test_dy7920_the_file_is_written_atomically_mode_0640_with_one_link_and_no_temporary_left(
    est,
):
    seal(est)
    supplier.supply(est.conf)
    supplier.supply(est.conf)
    names = sorted(p.name for p in est.inputs.iterdir())
    assert names == [supplier.LISTING_FILE]
    meta = (est.inputs / supplier.LISTING_FILE).stat()
    assert stat.S_IMODE(meta.st_mode) == 0o640
    assert meta.st_nlink == 1 and meta.st_uid == os.geteuid()


def test_dy7920_an_inputs_directory_that_cannot_be_written_refuses_and_leaves_the_previous_file(
    est, monkeypatch
):
    seal(est)
    supplier.supply(est.conf)
    before = (est.inputs / supplier.LISTING_FILE).read_bytes()
    seal(est, 1, "more")

    def fail(*args, **kwargs):
        raise OSError(30, "read-only file system")

    monkeypatch.setattr(os, "replace", fail)
    refused(est, "output_unwritable")
    assert (est.inputs / supplier.LISTING_FILE).read_bytes() == before


def test_dy7920_an_inputs_directory_that_is_wide_open_is_refused(est):
    seal(est)
    os.chmod(est.inputs, 0o777)
    refused(est, "output_unwritable")
    os.chmod(est.inputs, 0o750)
    supplier.supply(est.conf)


def test_dy7920_a_stale_temporary_file_of_its_own_is_swept_and_a_fresh_one_is_not(est):
    seal(est)
    stale = est.inputs / (".observation-" + "a" * 32)
    fresh = est.inputs / (".observation-" + "b" * 32)
    for path in (stale, fresh):
        path.write_bytes(b"left by a killed run")
    old = time.time() - 3600
    os.utime(stale, (old, old))
    assert receipts.TEMPORARY_NAME.fullmatch(stale.name)
    result = supplier.run(est.conf)
    assert result["swept"] == 1
    assert not stale.exists() and fresh.exists()


def test_dy7920_runs_at_the_same_moment_leave_one_valid_file_and_no_temporary(est):
    """Concurrent supplier runs: whichever finishes last wins; the directory holds one complete listing and nothing else."""
    made = seal(est, 4)
    errors = []

    def go():
        try:
            for _ in range(3):
                supplier.supply(est.conf)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not errors
    assert sorted(p.name for p in est.inputs.iterdir()) == [supplier.LISTING_FILE]
    doc = listing(est)
    assert doc["count"] == 4 and doc["complete"] is True
    assert {f["key"] for f in doc["files"]} == {
        digests.custody_key_digest(s.storage_key) for s in made
    }


# --- it cannot modify what it measures ----------------------------------------------------------------------------------


def test_dy7920_a_pass_leaves_the_storage_directory_byte_for_byte_time_for_time_as_it_was(
    est,
):
    seal(est, 3)
    (est.vault / "unrelated.txt").write_bytes(b"left alone")
    before = state(est.vault)
    for _ in range(3):
        supplier.supply(est.conf)
        supplier.run(est.conf)
    assert state(est.vault) == before


def test_dy7920_no_file_of_the_storage_directory_is_ever_opened_for_write(
    est, monkeypatch
):
    """Every open the module makes of a sealed file is read only and never follows a link."""
    made = seal(est, 2)
    names = {s.storage_key for s in made}
    opened = []
    real = os.open

    def record(path, flags, *args, **kwargs):
        opened.append((path, flags, kwargs.get("dir_fd")))
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", record)
    supplier.supply(est.conf)
    sealed = [(p, f) for p, f, _ in opened if p in names]
    assert [p for p, _ in sealed] == sorted(names)
    write = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND | os.O_EXCL
    for _, flags in sealed:
        assert flags & write == 0 and flags & os.O_NOFOLLOW
        assert flags & os.O_ACCMODE == os.O_RDONLY
    # The storage directory itself is opened read only as a directory, never created.
    directory = [f for p, f, _ in opened if p == str(est.vault)]
    assert directory and all(f & os.O_ACCMODE == os.O_RDONLY for f in directory)


FORBIDDEN_CALLS = {
    "os.unlink",
    "os.remove",
    "os.rename",
    "os.replace",
    "os.rmdir",
    "os.mkdir",
    "os.makedirs",
    "os.chmod",
    "os.chown",
    "os.truncate",
    "os.ftruncate",
    "os.write",
    "os.symlink",
    "os.link",
    "os.utime",
    "os.fchmod",
    "os.fchown",
    "shutil.rmtree",
    "shutil.copy",
    "shutil.move",
}


def calls_of(path):
    tree = ast.parse(path.read_text())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                out.append((f"{func.value.id}.{func.attr}", node))
            elif isinstance(func, ast.Name):
                out.append((func.id, node))
    return out


def test_dy7920_the_module_has_no_write_path_to_the_storage_directory():
    """Statically: the only write-like calls are the unlink of its own stale temporary files and the write of its one
    listing through `onboarding_receipts`; no `open(`, no write, no rename, no chmod, no copy of a sealed file."""
    path = ROOT / "workflow" / "onboarding_custody_supplier.py"
    found = calls_of(path)
    names = {name for name, _ in found}
    assert names & FORBIDDEN_CALLS == {"os.unlink"}
    assert "open" not in names and "shutil.copyfile" not in names
    for name, node in found:
        if name == "os.unlink":
            # only inside `sweep_temporaries`, on a name the temporary pattern matched, relative to its own directory
            assert any(k.arg == "dir_fd" for k in node.keywords)
    tree = ast.parse(path.read_text())
    sweepers = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "sweep_temporaries"
    ]
    assert len(sweepers) == 1
    first, last = sweepers[0].lineno, sweepers[0].end_lineno
    assert all(
        first <= node.lineno <= last for name, node in found if name == "os.unlink"
    )
    for name, node in found:
        if name == "os.open":
            flags = ast.unparse(node.args[1])
            assert not any(
                w in flags
                for w in ("O_WRONLY", "O_RDWR", "O_CREAT", "O_TRUNC", "O_APPEND")
            ), flags


def imports_of(path):
    tree = ast.parse(path.read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            imported |= {base, *(f"{base}.{a.name}" for a in node.names)}
    return imported, tree


def test_dy7920_it_imports_no_model_no_database_layer_no_key_and_no_network():
    imported, tree = imports_of(ROOT / "workflow" / "onboarding_custody_supplier.py")
    assert not [
        n
        for n in imported
        if n.startswith(
            (
                "django",
                "applications",
                "provisioning",
                "assessments",
                "correspondence",
                "agreements",
                "erasure",
                "crm",
                "firstgen",
                "cryptography",
                "socket",
                "ssl",
                "http",
                "urllib",
                "requests",
                "httpx",
                "smtplib",
                "imaplib",
                "subprocess",
            )
        )
    ]
    assert not [n for n in imported if n.endswith(".models") or ".models." in n]
    attributes = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not attributes & {"environ", "getenv", "putenv"}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert "settings" not in names


def test_dy7920_a_pass_makes_no_database_query_and_opens_no_connection(est):
    from django.db.backends.base.base import BaseDatabaseWrapper

    def refuse(*args, **kwargs):
        raise AssertionError("the supplier touched the database")

    seal(est)
    with pytest.MonkeyPatch.context() as patch:
        for name in ("ensure_connection", "connect", "cursor", "_cursor"):
            patch.setattr(BaseDatabaseWrapper, name, refuse)
        supplier.supply(est.conf)
    assert listing(est)["count"] == 1


def test_dy7920_the_supplier_holds_no_key_and_never_decrypts(est, monkeypatch):
    """The keystore is never imported or called: opening a sealed file would need a key this process does not have."""
    from agreements import keystore

    seal(est)

    def refuse(*args, **kwargs):
        raise AssertionError("the supplier reached for a key")

    for name in ("open", "unseal", "load", "wrapping_key", "configured"):
        if hasattr(keystore, name):
            monkeypatch.setattr(keystore, name, refuse)
    supplier.supply(est.conf)
    assert listing(est)["count"] == 1


# --- as its own process -------------------------------------------------------------------------------------------------------


def run_child(est, *, config=None, extra=()):
    """The supplier as its own process: a bare environment (no CATALYST_*, no DJANGO_SETTINGS_MODULE), no settings."""
    code = (
        "import os, sys\n"
        "from workflow import onboarding_receipts as r\n"
        "r.RUNTIME_OWNER = os.geteuid()\n"
        "from workflow import onboarding_custody_supplier as s\n"
        "status = s.main(sys.argv[1:])\n"
        "from django.apps import apps\n"
        "import django.conf\n"
        "models = sorted(m for m in sys.modules if m.endswith('.models') and m.split('.')[0] in "
        "{'applications', 'correspondence', 'workflow', 'agreements', 'provisioning', 'assessments', 'accounts'})\n"
        "loaded = sorted(m for m in sys.modules if m in {'agreements.keystore', 'agreements.storage', 'cryptography'})\n"
        "print('CHILD', apps.ready, models, loaded, django.conf.settings.configured)\n"
        "sys.exit(status)\n"
    )
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    return subprocess.run(
        [sys.executable, "-c", code, "--config", str(config or est.path), *extra],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def status(text):
    line = json.loads(text)
    if "elapsed_ms" in line:
        assert type(line.pop("elapsed_ms")) is int
    return line


def test_dy7920_run_as_its_own_process_it_needs_no_database_settings_models_or_keys(
    est,
):
    made = seal(est, 2)
    done = run_child(est)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    result = json.loads(lines[0])
    assert result["result"] == "written" and result["files"] == 2
    assert "reason" not in result
    assert (
        lines[1] == "CHILD False [] [] False"
    )  # no app registry, no model, no key store, no settings
    assert listing(est)["count"] == 2
    for sealed in made:
        for text in (done.stdout, done.stderr):
            assert sealed.storage_key not in text and sealed.cipher_sha256 not in text
            assert digests.custody_key_digest(sealed.storage_key) not in text
    assert str(est.vault) not in done.stdout + done.stderr


def test_dy7920_run_as_its_own_process_a_bad_configuration_exits_2_with_a_code_and_writes_nothing(
    est,
):
    est.path.chmod(0o666)  # another user could rewrite it: refused
    done = run_child(est)
    assert done.returncode == 2 and status(done.stdout.splitlines()[0]) == {
        "reason": "not_configured",
        "result": "refused",
        "role": "custody_supplier",
    }
    assert list(est.inputs.iterdir()) == []
    est.path.chmod(0o640)
    done = run_child(est, config=est.tmp / "absent.json")
    assert done.returncode == 2
    done = run_child(est, extra=("--require-environment", "production"))
    assert done.returncode == 2  # the launcher's refusal of any environment but its own
    assert list(est.inputs.iterdir()) == []
    done = run_child(est, extra=("--unknown-argument", "marker-value"))
    assert done.returncode == 2 and "marker-value" not in done.stdout + done.stderr


@pytest.fixture
def command(est):
    return lambda: supplier.main(["--config", str(est.path)])


def test_dy7920_a_shortened_option_is_refused(est, capsys):
    """argparse completes a shortened name by default: `--conf` would then be read as `--config`."""
    with pytest.raises(SystemExit) as ended:
        supplier.main(["--conf", str(est.path)])
    assert ended.value.code == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "not_configured"


def test_dy7920_the_command_exits_0_on_a_listing_1_on_a_refusal_and_2_on_a_bad_configuration(
    est, command, monkeypatch, capsys
):
    seal(est)
    assert command() == 0
    out = json.loads(capsys.readouterr().out)
    assert out["result"] == "written" and out["files"] == 1
    assert set(out) >= {
        "hashed_bytes",
        "listing_bytes",
        "vanished",
        "swept",
        "elapsed_ms",
    }
    monkeypatch.setattr(supplier, "MAX_FILES", 0)
    assert command() == 1
    assert status(capsys.readouterr().out) == {
        "reason": "too_many_files",
        "result": "refused",
        "role": "custody_supplier",
    }
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid() + 1)
    assert command() == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "not_configured"


def test_dy7920_an_unforeseen_failure_is_a_code_and_never_its_text(
    est, command, monkeypatch, capsys, caplog
):
    def explode(*args):
        raise RuntimeError("marker-secret-text")

    monkeypatch.setattr(supplier, "measure", explode)
    with caplog.at_level(logging.DEBUG):
        assert command() == 1
    seen = capsys.readouterr()
    assert json.loads(seen.out)["reason"] == "unexpected"
    for text in (seen.out, seen.err, caplog.text):
        assert "marker-secret-text" not in text
    assert "RuntimeError" in caplog.text


def test_dy7920_no_name_digest_key_or_path_reaches_a_log_or_the_output(
    est, command, capsys, caplog
):
    made = seal(est, 2)
    with caplog.at_level(logging.DEBUG):
        assert command() == 0
    seen = capsys.readouterr()
    for sealed in made:
        for text in (seen.out, seen.err, caplog.text):
            assert sealed.storage_key not in text
            assert sealed.cipher_sha256 not in text
            assert digests.custody_key_digest(sealed.storage_key) not in text
            assert sealed.key_ref not in text
    for text in (seen.out, seen.err, caplog.text):
        assert str(est.vault) not in text and str(est.inputs) not in text


def test_dy7920_the_configuration_has_exactly_the_documented_keys_and_is_owned_like_the_publishers(
    est,
):
    assert supplier.load_config(est.path)["storage"] == est.conf["storage"]
    assert supplier.REQUIRED == {"environment", "storage", "inputs"}

    def write(conf, mode=0o640):
        est.path.write_text(json.dumps(conf))
        est.path.chmod(mode)

    for changes in (
        {"unknown": 1},
        {"storage": "relative/custody"},
        {"inputs": "relative/inputs"},
        {"environment": "elsewhere"},
        {
            "storage": est.conf["inputs"]
        },  # the measured directory is never the written one
        {"inputs": ""},
        {"storage": 7},
    ):
        write({**est.conf, **changes})
        with pytest.raises((ValueError, TypeError)):
            supplier.load_config(est.path)
    for name in supplier.REQUIRED:
        write({k: v for k, v in est.conf.items() if k != name})
        with pytest.raises(ValueError):
            supplier.load_config(est.path)
    write(est.conf, mode=0o660)
    with pytest.raises(ValueError):
        supplier.load_config(est.path)
    write(est.conf)
    assert supplier.load_config(est.path)["environment"] == "test"


def test_dy7920_it_declares_its_own_kind_and_that_kind_needs_no_database_role():
    assert supplier.KIND == "supply_custody"
    assert supplier.KIND in runtime.KINDS and supplier.KIND in runtime.SUPPLY_KINDS
    assert supplier.KIND not in runtime.ENFORCED_KINDS
    assert supplier.KIND not in runtime.CAPTURE_KINDS


# --- the supplier's own check of its view, and what it does not read -------------------------------------------------


def test_dy7920_in_production_a_view_that_holds_a_hidden_path_refuses_before_anything_is_read(
    est, monkeypatch
):
    seal(est)
    visible = est.tmp / "shadow"
    visible.write_text("synthetic")
    supplier.supply(est.conf)  # outside production the check does not apply
    stale = est.inputs / (".observation-" + "a" * 32)
    stale.write_text("{}")
    os.utime(stale, (time.time() - 3600,) * 2)
    before = {p.name: p.read_bytes() for p in est.inputs.iterdir()}

    def measured(*args):
        raise AssertionError("measured through a view that is too wide")

    monkeypatch.setattr(supplier, "measure", measured)
    for hidden in (visible, est.tmp / "link"):
        if hidden.name == "link":
            hidden.symlink_to(est.tmp / "nowhere")  # a dangling link is visible too
        monkeypatch.setattr(
            supplier, "HIDDEN_PATHS", (str(est.tmp / "no"), str(hidden))
        )
        for call in (supplier.supply, supplier.run):
            with pytest.raises(supplier.Refused) as exc:
                call({**est.conf, "environment": "production"})
            assert exc.value.code == "view_too_wide"
    assert {p.name: p.read_bytes() for p in est.inputs.iterdir()} == before


def test_dy7920_in_production_an_empty_view_is_measured(est, monkeypatch):
    seal(est)
    monkeypatch.setattr(supplier, "HIDDEN_PATHS", (str(est.tmp / "absent"),))
    assert supplier.run({**est.conf, "environment": "production"})["files"] == 1


def test_dy7920_the_paths_a_view_may_not_hold_are_these():
    assert supplier.HIDDEN_PATHS == (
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


@pytest.mark.parametrize("mode", [0o640, 0o620, 0o604, 0o602, 0o660])
def test_dy7920_a_sealed_file_the_group_or_others_may_read_or_write_refuses(est, mode):
    (sealed,) = seal(est)
    (est.vault / sealed.storage_key).chmod(mode)
    refused(est, "unreadable_file")


def test_dy7920_a_subdirectory_of_the_storage_directory_is_neither_read_nor_an_obstacle(
    est,
):
    """`storage` must be the application's own storage directory: a sealed file below it is not listed, and a directory in
    it, such as the target of a restore, does not stop the pass."""
    (sealed,) = seal(est)
    below = est.vault / "restored"
    below.mkdir(mode=0o700)
    (below / ("f" * 32 + ".pdf")).write_bytes(b"synthetic")
    supplier.supply(est.conf)
    assert [f["key"] for f in listing(est)["files"]] == [
        digests.custody_key_digest(sealed.storage_key)
    ]
