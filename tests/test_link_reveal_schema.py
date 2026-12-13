"""bbl.14.1: the inert `one_time_link` credential mode: its reveal columns, the database trigger that keeps the sealed
password short-lived and the reveal single, the sealing module and the start-up guard. Synthetic only: every address is
`.test`, every password and key is invented, and nothing here selects the mode in a running process (the setting still
refuses it until bbl.14.4)."""

import contextlib
import hashlib
import secrets
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, transaction
from django.db.models.functions import Now
from django.utils import timezone
from psycopg import errors

from agreements import keystore
from applications.models import Application
from config import guards, runtime
from correspondence.models import StaffItem
from erasure import catalog, service
from provisioning import core, credentials, reveal
from provisioning.models import (
    AddressReservation,
    CredentialSetup,
    ProvisioningRequest,
)
from tests.support import manage_as_owner
from tests.test_parity_mxroute import approved, otp, password_template  # noqa: F401
from tests.test_provisioning import (  # noqa: F401  (fixture chain and helpers)
    a,
    c,
    d,
    ev,
    g,
    h,
    k,
    p2,
    run_worker,
    tls,
)
from tests.test_custody_encryption import command, custody  # noqa: F401  (fixture)
from tests.test_custody_rotation import documents, head, wrapped_ids
from tests.test_erasure import decided, erase, subject  # noqa: F401
from tests.test_parity_mxroute import mx  # noqa: F401
from workflow import journal
from workflow.models import PendingAction

PASSWORD = "Synthetic-Pass-0042x"  # gitleaks:allow (synthetic; never a real credential)
WRAPPING = "ab" * 31 + "cd"  # 64 lower-case hex, synthetic
OTHER_WRAPPING = "12" * 31 + "ef"
LINK_STATES = ("invited", "presented")


@pytest.fixture(autouse=True)
def keep_the_declared_process_kind(monkeypatch):
    """The worker command declares the process a worker for good; give the next test the kind this one found."""
    monkeypatch.setitem(runtime._declared, "kind", runtime.process_kind())


@pytest.fixture
def wrapping(settings):
    settings.CATALYST_CUSTODY_WRAPPING_KEY = WRAPPING
    return WRAPPING


def sha(token):
    return hashlib.sha256(token.encode()).hexdigest()


def sealed(password=PASSWORD, public_id=None, token=None):
    """(blob, token, public_id, token_sha256) sealed under the current wrapping key."""
    token = token or secrets.token_urlsafe(32)
    public_id = public_id or uuid.uuid4()
    blob = reveal.seal(
        password, token=token, public_id=public_id, token_sha256=sha(token)
    )
    return blob, token, public_id, sha(token)


# --- the sealing module ----------------------------------------------------------------------------------------------


def test_bbl141_a_sealed_password_opens_with_its_own_token_row_and_key(wrapping):
    blob, token, pid, digest = sealed()
    assert blob[:1] == b"\x01" and PASSWORD.encode() not in blob
    for form in (
        blob,
        bytearray(blob),
        memoryview(blob),
    ):  # what the driver may hand back
        assert (
            reveal.open_sealed(form, token=token, public_id=pid, token_sha256=digest)
            == PASSWORD
        )
    again = reveal.seal(PASSWORD, token=token, public_id=pid, token_sha256=digest)
    assert again != blob  # a fresh nonce each time
    unicode_password = "Pässwörd-ünïcode-9"
    other = reveal.seal(
        unicode_password, token=token, public_id=pid, token_sha256=digest
    )
    assert (
        reveal.open_sealed(other, token=token, public_id=pid, token_sha256=digest)
        == unicode_password
    )


def code_of(call):
    with pytest.raises(reveal.RevealError) as caught:
        call()
    assert (
        str(caught.value) == caught.value.code
    )  # the message is the code and nothing else
    return caught.value.code


def test_bbl141_the_wrong_token_or_a_different_key_does_not_open_it(wrapping, settings):
    blob, token, pid, digest = sealed()
    wrong = secrets.token_urlsafe(
        32
    )  # a self-consistent pair that is not the sealed one
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=wrong, public_id=pid, token_sha256=sha(wrong)
            )
        )
        == "reveal_decrypt_failed"
    )
    settings.CATALYST_CUSTODY_WRAPPING_KEY = OTHER_WRAPPING
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=token, public_id=pid, token_sha256=digest
            )
        )
        == "reveal_decrypt_failed"
    )


def test_bbl141_a_ciphertext_moved_to_another_row_or_token_does_not_open(wrapping):
    blob, token, pid, digest = sealed()
    other_row = uuid.uuid4()
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=token, public_id=other_row, token_sha256=digest
            )
        )
        == "reveal_decrypt_failed"
    )
    # A reissue replaces the token and its hash on the row: the old ciphertext does not open under the new pair.
    renewed = secrets.token_urlsafe(32)
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=renewed, public_id=pid, token_sha256=sha(renewed)
            )
        )
        == "reveal_decrypt_failed"
    )


def test_bbl141_a_token_that_does_not_hash_to_the_rows_digest_is_refused_before_any_key_is_derived(
    wrapping, monkeypatch
):
    blob, token, pid, digest = sealed()
    derived = []
    monkeypatch.setattr(reveal, "_row_key", lambda *a: derived.append(a))
    for bad_token, bad_digest in (
        (token, sha("another")),  # a different row hash
        (token + "x", digest),  # a different token
        (token, digest.upper()),  # not the lower-case hex the row stores
        (token, digest[:-1]),
        (
            token[:42],
            sha(token[:42]),
        ),  # self-consistent but shorter than anything we mint
        ("", sha("")),
        (None, digest),
        (token, None),
    ):
        assert (
            code_of(
                lambda: reveal.open_sealed(
                    blob, token=bad_token, public_id=pid, token_sha256=bad_digest
                )
            )
            == "reveal_token_mismatch"
        )
        assert (
            code_of(
                lambda: reveal.seal(
                    PASSWORD, token=bad_token, public_id=pid, token_sha256=bad_digest
                )
            )
            == "reveal_token_mismatch"
        )
    assert derived == []


def test_bbl141_text_that_cannot_be_encoded_is_a_reveal_error_not_a_crash(wrapping):
    blob, token, pid, digest = sealed()
    lone = "\ud800" * 43  # a lone surrogate cannot be encoded as UTF-8
    assert (
        code_of(
            lambda: reveal.seal(
                PASSWORD, token=lone, public_id=pid, token_sha256=digest
            )
        )
        == "reveal_token_mismatch"
    )
    assert (
        code_of(
            lambda: reveal.seal(
                "pass\ud800word", token=token, public_id=pid, token_sha256=digest
            )
        )
        == "reveal_blob_invalid"
    )
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=token, public_id="\u00e9", token_sha256=digest
            )
        )
        == "reveal_key_unavailable"
    )


def test_bbl141_the_sealing_functions_hide_their_locals_from_crash_reports(wrapping):
    # Django 5.2's sensitive_variables sets the marker on the wrapper when it is first called, so call both functions
    # here rather than depend on an earlier test having called them (hosted shards run this test first).
    blob, token, public_id, digest = sealed()
    reveal.open_sealed(blob, token=token, public_id=public_id, token_sha256=digest)
    for function in (reveal.seal, reveal.open_sealed):
        assert function.sensitive_variables == "__ALL__"


KNOWN_TOKEN = "Zm9vYmFy" * 6
KNOWN_ROW = uuid.UUID("00000000-0000-4000-8000-000000000001")
KNOWN_BLOB = (  # derived independently of this module from the construction in its docstring
    "01000102030405060708090a0bcdc1b1a2ecaf057d77a0a2f6eb292af0d0ff7f9d64be0e9ad1659e3d6e09372b55624dfd"
)


def test_bbl141_a_known_answer_pins_the_key_derivation_labels_and_associated_data(
    wrapping, monkeypatch
):
    """A refactor of the HKDF labels, salt order or AAD would strand every live link: this fails the build instead."""
    monkeypatch.setattr(reveal, "_nonce", lambda: bytes(range(12)))
    digest = sha(KNOWN_TOKEN)
    assert digest == "9a9af8bb4d263986a4a8a8888fd23e6b3111ce97fbe667e10fb175120e726460"
    made = reveal.seal(
        PASSWORD, token=KNOWN_TOKEN, public_id=KNOWN_ROW, token_sha256=digest
    )
    assert made.hex() == KNOWN_BLOB
    assert (
        reveal.open_sealed(
            bytes.fromhex(KNOWN_BLOB),
            token=KNOWN_TOKEN,
            public_id=KNOWN_ROW,
            token_sha256=digest,
        )
        == PASSWORD
    )


@pytest.mark.parametrize("value", ["", "not-hex", "ab" * 31, "AB" * 32])
def test_bbl141_a_missing_or_invalid_wrapping_key_fails_closed(settings, value):
    settings.CATALYST_CUSTODY_WRAPPING_KEY = WRAPPING
    blob, token, pid, digest = sealed()
    settings.CATALYST_CUSTODY_WRAPPING_KEY = value
    assert (
        code_of(
            lambda: reveal.seal(
                PASSWORD, token=token, public_id=pid, token_sha256=digest
            )
        )
        == "reveal_key_unavailable"
    )
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=token, public_id=pid, token_sha256=digest
            )
        )
        == "reveal_key_unavailable"
    )


def test_bbl141_a_tampered_or_malformed_blob_does_not_open(wrapping):
    blob, token, pid, digest = sealed()

    def opened(value):
        return reveal.open_sealed(
            value, token=token, public_id=pid, token_sha256=digest
        )

    flipped = bytearray(blob)
    flipped[-1] ^= 0x01
    assert code_of(lambda: opened(bytes(flipped))) == "reveal_decrypt_failed"
    nonce = bytearray(blob)
    nonce[3] ^= 0x01
    assert code_of(lambda: opened(bytes(nonce))) == "reveal_decrypt_failed"
    assert code_of(lambda: opened(b"\x02" + blob[1:])) == "reveal_blob_invalid"
    assert code_of(lambda: opened(blob[:20])) == "reveal_blob_invalid"
    assert code_of(lambda: opened(b"")) == "reveal_blob_invalid"
    assert code_of(lambda: opened(None)) == "reveal_blob_invalid"


def test_bbl141_a_reader_of_the_database_alone_cannot_open_it(wrapping):
    """What a database or backup reader holds: the public id, the token's SHA-256 and the ciphertext. The key needs the
    unhashed token, so the hash (or any guess built from the row) opens nothing, and neither does the wrapping key
    alone with no token. A guess is tried with a digest that matches it, so the digest check is not what stops it."""
    blob, token, pid, digest = sealed()
    for guess in (
        digest,
        digest + digest[:-21],
        str(pid) * 2,
        WRAPPING + WRAPPING[:-21],
    ):
        assert len(guess) >= reveal.MIN_TOKEN_CHARS
        assert (
            code_of(
                lambda: reveal.open_sealed(
                    blob, token=guess, public_id=pid, token_sha256=sha(guess)
                )
            )
            == "reveal_decrypt_failed"
        )
        assert (  # offered with the row's own digest it is refused outright
            code_of(
                lambda: reveal.open_sealed(
                    blob, token=guess, public_id=pid, token_sha256=digest
                )
            )
            == "reveal_token_mismatch"
        )
    assert PASSWORD not in repr(blob)


def test_bbl141_unusable_inputs_to_seal_are_refused_without_echoing_them(wrapping):
    token = secrets.token_urlsafe(32)
    pid = uuid.uuid4()
    for password in ("", None, "x" * 300):
        assert (
            code_of(
                lambda: reveal.seal(
                    password, token=token, public_id=pid, token_sha256=sha(token)
                )
            )
            == "reveal_blob_invalid"
        )
    assert (
        code_of(
            lambda: reveal.seal(
                PASSWORD, token=token, public_id=pid, token_sha256="short"
            )
        )
        == "reveal_token_mismatch"
    )


# --- the row, its CHECKs and the trigger ---------------------------------------------------------------------------


def request_row():
    n = uuid.uuid4().hex[:10]
    email = f"link-{n}@example.test"
    app = Application.objects.create(
        email=email, email_key=email, display_name="Synthetic Link"
    )
    reservation = AddressReservation.objects.create(
        application=app,
        local_part=f"link.{n}",
        domain="example.test",
        basis="naming_rule",
    )
    return ProvisioningRequest.objects.create(
        application=app,
        reservation=reservation,
        method="api",
        quota_mb=1,
        send_limit=1,
        prerequisite_digest="0" * 64,
    )


def setup_row(
    *, mode="one_time_link", state="invitation_pending", ciphertext=None, **fields
):
    """A series on a fresh request. A series past `invitation_pending` carries its token and expiry (the 0008 CHECK)."""
    token = secrets.token_urlsafe(32)
    if state in ("invited", "presented", "set_pending", "completed"):
        fields.setdefault("token_sha256", sha(token))
        fields.setdefault("expires_at", timezone.now() + timedelta(hours=1))
    return CredentialSetup.objects.create(
        request=request_row(),
        series=0,
        recipient="applicant@example.test",
        mode=mode,
        state=state,
        reveal_ciphertext=ciphertext,
        **fields,
    )


def blob(n=1):
    return b"\x01" + bytes([n]) * 40


def update(row, **fields):
    return CredentialSetup.objects.filter(pk=row.pk).update(**fields)


def stored(row):
    value = (
        CredentialSetup.objects.filter(pk=row.pk)
        .values_list("reveal_ciphertext", flat=True)
        .get()
    )
    return None if value is None else bytes(value)


@contextlib.contextmanager
def refused(match=""):
    with pytest.raises(DatabaseError) as caught, transaction.atomic():
        yield
    assert match in str(caught.value), str(caught.value)


@pytest.mark.django_db
def test_bbl141_a_live_link_series_holds_its_sealed_password(wrapping):
    token = secrets.token_urlsafe(32)
    pid = uuid.uuid4()
    sealed_value = reveal.seal(
        PASSWORD, token=token, public_id=pid, token_sha256=sha(token)
    )
    row = setup_row(
        state="invited", ciphertext=sealed_value, public_id=pid, token_sha256=sha(token)
    )
    assert (
        reveal.open_sealed(
            stored(row), token=token, public_id=pid, token_sha256=row.token_sha256
        )
        == PASSWORD
    )
    row = CredentialSetup.objects.get(pk=row.pk)
    assert (
        "reveal_ciphertext" in row.get_deferred_fields()
    )  # never selected unless asked for
    update(row, state="presented")
    assert stored(row) == sealed_value  # presented still holds it


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fields,constraint",
    [
        ({"state": "completed", "completed_at": Now()}, "setup_reveal_ciphertext_live"),
        ({"state": "expired"}, "setup_reveal_ciphertext_live"),
        ({"state": "superseded"}, "setup_reveal_ciphertext_live"),
        ({"state": "cancelled"}, "setup_reveal_ciphertext_live"),
        ({"state": "invitation_pending"}, "setup_reveal_ciphertext_live"),
        ({"state": "set_pending"}, "setup_reveal_ciphertext_live"),
        ({"state": "invited", "mode": "set_your_own"}, "setup_reveal_ciphertext_live"),
        (
            {"state": "invited", "mode": "one_time_password"},
            "setup_reveal_ciphertext_live",
        ),
    ],
)
def test_bbl141_a_row_inserted_with_a_ciphertext_outside_a_live_link_series_is_refused(
    fields, constraint
):
    with refused(constraint):
        setup_row(ciphertext=blob(), **fields)


@pytest.mark.django_db
def test_bbl141_revealed_at_is_held_to_a_completed_link_series_by_a_check():
    with refused("setup_revealed_consistent"):
        setup_row(state="invited", revealed_at=timezone.now())
    with refused("setup_revealed_consistent"):
        setup_row(
            mode="set_your_own",
            state="completed",
            completed_at=Now(),
            revealed_at=timezone.now(),
        )
    row = setup_row(state="completed", completed_at=Now(), revealed_at=timezone.now())
    assert row.pk


@pytest.mark.django_db
def test_bbl141_an_unknown_mode_is_refused_and_the_three_known_modes_are_accepted():
    with refused("setup_mode_valid"):
        setup_row(mode="emailed")
    for mode in ("set_your_own", "one_time_password", "one_time_link"):
        assert setup_row(mode=mode).mode == mode


@pytest.mark.django_db
@pytest.mark.parametrize(
    "start,end",
    [
        ("invited", "completed"),
        ("presented", "completed"),
        ("invited", "expired"),
        ("invited", "superseded"),
        ("presented", "superseded"),
        ("invited", "cancelled"),
        ("presented", "cancelled"),
    ],
)
def test_bbl141_every_exit_from_a_live_link_series_destroys_the_ciphertext(start, end):
    row = setup_row(state=start, ciphertext=blob())
    fields = {"state": end}
    if end == "completed":
        fields |= {"completed_at": Now(), "revealed_at": Now()}
    assert update(row, **fields) == 1
    assert stored(row) is None  # the trigger nulled it; no caller had to
    assert CredentialSetup.objects.get(pk=row.pk).state == end


@pytest.mark.django_db
def test_bbl141_an_exit_cannot_carry_a_different_ciphertext_with_it():
    row = setup_row(state="invited", ciphertext=blob(1))
    with refused("never replaced"):
        update(row, state="expired", reveal_ciphertext=blob(2))
    assert stored(row) == blob(1)


@pytest.mark.django_db
def test_bbl141_a_sealed_password_is_never_replaced_and_a_cleared_row_cannot_be_rearmed():
    row = setup_row(state="invited", ciphertext=blob(1))
    with refused("never replaced"):
        update(row, reveal_ciphertext=blob(2))
    assert stored(row) == blob(1)
    assert (
        update(row, reveal_ciphertext=None) == 1
    )  # clearing in place is always allowed
    assert stored(row) is None
    for state in ("invited", "presented"):
        update(row, state=state)
        with refused("never replaced"):
            update(
                row, reveal_ciphertext=blob(3)
            )  # a cleared row still live is not re-armed
    assert stored(row) is None


@pytest.mark.django_db
def test_bbl141_the_worker_result_write_arms_a_pre_link_series_exactly_once():
    pending = setup_row(state="invitation_pending")
    token = secrets.token_urlsafe(32)
    assert (
        update(
            pending,
            state="invited",
            token_sha256=sha(token),
            expires_at=timezone.now() + timedelta(hours=1),
            reveal_ciphertext=blob(1),
        )
        == 1
    )
    assert stored(pending) == blob(1)
    sending = setup_row(state="invitation_sending")
    update(
        sending,
        state="invited",
        token_sha256=sha(token + "1"),
        expires_at=timezone.now() + timedelta(hours=1),
        reveal_ciphertext=blob(1),
    )
    assert stored(sending) == blob(1)
    waiting = setup_row(state="set_pending")
    update(waiting, state="invited", reveal_ciphertext=blob(1))
    assert stored(waiting) == blob(1)
    # Armed in place (state unchanged, so not the result write) is refused, as is arming without moving to invited.
    live = setup_row(state="invited")
    with refused("never replaced"):
        update(live, reveal_ciphertext=blob(1))
    plain = setup_row(state="set_pending")
    with refused():
        update(plain, reveal_ciphertext=blob(1))


@pytest.mark.django_db
def test_bbl141_a_live_link_series_cannot_move_back_to_a_state_that_could_arm_it_again():
    row = setup_row(state="invited", ciphertext=blob(1))
    update(row, reveal_ciphertext=None)
    for earlier in ("invitation_pending", "invitation_sending", "set_pending"):
        with refused("never replaced"):
            update(row, state=earlier, reveal_ciphertext=blob(2))
        with refused("never replaced"):
            update(row, state=earlier)
    assert CredentialSetup.objects.get(pk=row.pk).state == "invited"


@pytest.mark.django_db
def test_bbl141_a_settled_series_is_final_and_cannot_be_armed():
    row = setup_row(state="invited", ciphertext=blob())
    update(row, state="expired")
    with refused():
        update(row, state="invited", reveal_ciphertext=blob())
    with refused():
        update(row, reveal_ciphertext=blob())
    assert stored(row) is None


@pytest.mark.django_db
def test_bbl141_revealed_at_is_written_once():
    row = setup_row(state="invited", ciphertext=blob())
    first = timezone.now()
    assert update(row, state="completed", completed_at=first, revealed_at=first) == 1
    for later in (first + timedelta(seconds=5), None):
        with refused("written once"):
            update(row, revealed_at=later)
    assert CredentialSetup.objects.get(pk=row.pk).revealed_at == first


@pytest.mark.django_db
def test_bbl141_revealed_at_is_set_only_by_the_update_that_completes_a_live_series():
    now = timezone.now()
    for state in ("invited", "presented"):
        live = setup_row(state=state, ciphertext=blob())
        with refused("written once"):  # in place, without completing
            update(live, revealed_at=now)
        assert update(live, state="completed", completed_at=now, revealed_at=now) == 1
    # A series that completed without being revealed cannot be marked revealed afterwards.
    unrevealed = setup_row(state="invited", ciphertext=blob())
    update(unrevealed, state="completed", completed_at=now)
    with refused("written once"):
        update(unrevealed, revealed_at=now)
    # Nor can a series leave through any other state carrying one (the CHECK, then the trigger, hold it).
    for end in ("expired", "superseded", "cancelled"):
        row = setup_row(state="invited", ciphertext=blob())
        with refused():
            update(row, state=end, revealed_at=now)
    pending = setup_row(state="invitation_pending")
    with refused("written once"):
        update(pending, revealed_at=now)


@pytest.mark.django_db
def test_bbl141_the_workers_sequence_runs_from_a_token_less_series_to_a_live_link():
    """The worker commits set_pending before any token exists (password_welcome), then writes the token, the expiry and
    the sealed password in one UPDATE to invited. The helper's token pre-fill is deliberately not used."""
    row = setup_row(state="invitation_pending")
    assert row.token_sha256 == "" and row.expires_at is None
    assert update(row, state="set_pending", set_started_at=Now(), set_attempts=1) == 1
    swept = CredentialSetup.objects.get(pk=row.pk)
    assert (swept.state, swept.token_sha256) == (
        "set_pending",
        "",
    )  # a timed-out round can still be swept
    token = secrets.token_urlsafe(32)
    assert (
        update(
            row,
            state="invited",
            token_sha256=sha(token),
            expires_at=timezone.now() + timedelta(hours=1),
            reveal_ciphertext=blob(1),
        )
        == 1
    )
    live = CredentialSetup.objects.get(pk=row.pk)
    assert (live.state, live.token_sha256) == ("invited", sha(token))
    assert stored(row) == blob(1)
    # The recovery the sweep depends on: a set_pending series with no token can still be superseded or made uncertain.
    stuck = setup_row(state="invitation_pending")
    update(stuck, state="set_pending")
    assert update(stuck, state="set_uncertain") == 1


@pytest.mark.django_db
def test_bbl141_the_token_less_set_pending_exemption_is_only_for_a_link_series():
    for mode in ("set_your_own", "one_time_password"):
        row = setup_row(mode=mode, state="invitation_pending")
        if mode == "set_your_own":
            with refused("setup_invited_has_token"):
                update(row, state="set_pending")
        else:
            assert (
                update(row, state="set_pending") == 1
            )  # the password mode never had one (0008)
    link = setup_row(state="invitation_pending")
    update(link, state="set_pending")
    for end in ("invited", "completed"):
        with refused("setup_invited_has_token"):
            update(
                link, state=end
            )  # no token and expiry: the live and completed states still need them
    with refused("setup_invited_has_token"):
        update(link, state="invited", reveal_ciphertext=blob())


@pytest.mark.django_db
def test_bbl141_the_earlier_rules_of_the_trigger_still_hold_for_every_mode():
    for mode in ("set_your_own", "one_time_password", "one_time_link"):
        row = setup_row(mode=mode, state="invited", token_sha256=sha("fixed-" + mode))
        with refused("identity and token are fixed"):
            update(row, token_sha256=sha("changed"))
        update(row, state="expired")
        with refused("identity and token are fixed"):
            update(row, state="invited")  # a settled series is final
    for state in ("invitation_uncertain", "set_uncertain"):
        row = setup_row(mode="one_time_link", state=state)
        with refused("identity and token are fixed"):
            update(row, state="cancelled")
        assert update(row, state="superseded") == 1


@pytest.mark.django_db
def test_bbl141_an_unaffected_set_your_own_series_runs_its_flow_untouched():
    """The default flow does not know the new columns: invited, presented, set_pending, completed as before."""
    row = setup_row(mode="set_your_own", state="invited")
    for state in ("presented", "set_pending", "invited", "presented", "set_pending"):
        assert update(row, state=state) == 1
    assert update(row, state="completed", completed_at=Now()) == 1
    assert stored(row) is None


# --- grants, roles and reversibility (committed) -------------------------------------------------------------------


def test_bbl141_grants_and_the_owner_cannot_bypass_the_trigger(
    privileged_reset, settings
):
    from django.conf import settings as django_settings

    roles = django_settings.CATALYST_DB_ROLES
    row = setup_row(state="invited", ciphertext=blob(1))
    owner = privileged_reset.connect("owner", autocommit=True)
    for sql in (
        "UPDATE provisioning_credentialsetup SET mode = 'set_your_own' WHERE id = %s",
        "UPDATE provisioning_credentialsetup SET recipient = 'mallory@example.test' WHERE id = %s",
        "UPDATE provisioning_credentialsetup SET reveal_ciphertext = '\\x0102'::bytea WHERE id = %s",
        "DELETE FROM provisioning_credentialsetup WHERE id = %s",
    ):
        with pytest.raises((errors.InsufficientPrivilege, errors.RaiseException)):
            owner.execute(sql, [row.pk])
    with pytest.raises((errors.InsufficientPrivilege, errors.RaiseException)):
        owner.execute("TRUNCATE provisioning_credentialsetup")
    assert stored(row) == blob(1)

    def has(role, column, privilege):
        return owner.execute(
            "SELECT has_column_privilege(%s, 'provisioning_credentialsetup', %s, %s)",
            [roles[role], column, privilege],
        ).fetchone()[0]

    for column in ("reveal_ciphertext", "revealed_at"):
        assert has("app", column, "UPDATE") and has("app", column, "SELECT")
        assert not has("source", column, "UPDATE") and not has(
            "source", column, "INSERT"
        )
    assert has("source", "revealed_at", "SELECT")
    assert not has(
        "source", "reveal_ciphertext", "SELECT"
    )  # the secret column is never the observer's
    assert not has(
        "app", "mode", "UPDATE"
    )  # the mode stays fixed for the application role too

    # A whole-row ORM read selects every column except the sealed one, so the source role can make it.
    query = str(CredentialSetup.objects.filter(pk=row.pk).query)
    assert "reveal_ciphertext" not in query and "revealed_at" in query
    source = privileged_reset.connect("source", autocommit=True)
    assert source.execute(query).fetchone() is not None
    with pytest.raises(errors.InsufficientPrivilege):
        source.execute("SELECT reveal_ciphertext FROM provisioning_credentialsetup")
    update(row, state="cancelled")  # leave nothing live


def test_bbl141_migration_0011_reverses_to_0010_and_returns(privileged_reset, decided):
    owner = privileged_reset.connect("owner", autocommit=True)

    def erase_body():
        return owner.execute(
            "SELECT prosrc FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'public' AND p.proname = 'catalyst_erase'"
        ).fetchone()[0]

    def body():
        return owner.execute(
            "SELECT prosrc FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'public' AND p.proname = 'catalyst_credential_setup_fixed'"
        ).fetchone()[0]

    def columns():
        return {
            r[0]
            for r in owner.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_name = 'provisioning_credentialsetup'"
            ).fetchall()
        }

    before = body()
    assert (
        "reveal_ciphertext" in before
        and len(catalog.BRANCH_PATTERN.findall(before)) <= 1
    )
    assert (
        "reveal_ciphertext" in erase_body()
    )  # the CE012 gate is in the current erase function
    branches = len(catalog.BRANCH_PATTERN.findall(before))
    try:
        manage_as_owner("migrate", "provisioning", "0010", "--verbosity", "0")
        assert not {"reveal_ciphertext", "revealed_at"} & columns()
        earlier = body()
        assert "reveal_ciphertext" not in earlier and "NEW.mode" in earlier
        assert len(catalog.BRANCH_PATTERN.findall(earlier)) == branches
        # The reverse rebuilt the erase function for the schema without the column: it names nothing that is gone, and
        # (called once, on an erasable subject) it runs instead of failing on a missing column.
        assert "reveal_ciphertext" not in erase_body()
        reversed_subject = subject(
            email="reverse-erase@example.test", name="Reverse Example"
        )
        assert erase(privileged_reset, reversed_subject.public_ref).status == "erased"
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert {"reveal_ciphertext", "revealed_at"} <= columns()
    assert body() == before


def test_bbl141_the_source_grant_survives_a_reverse_and_reapply_of_the_workflow_grants(
    privileged_reset,
):
    """Workflow 0009's reverse revokes exactly the columns it granted, so 0011's own grant of `revealed_at` is untouched
    by reversing it, and a reverse and reapply of the graph (the erasure and release tests do this to the shared test
    database) never leaves the observer unable to read a whole credential setup row. The two migrations need no order
    between them (bbl.14.4 narrowed 0009's reverse and dropped 0011's dependency on it)."""
    import importlib

    from django.conf import settings as django_settings

    dependencies = importlib.import_module(
        "provisioning.migrations.0011_credential_reveal"
    ).Migration.dependencies
    assert ("workflow", "0009_source_role_grants") not in dependencies
    source = django_settings.CATALYST_DB_ROLES["source"]
    owner = privileged_reset.connect("owner", autocommit=True)

    def readable(column):
        return owner.execute(
            "SELECT has_column_privilege(%s, 'provisioning_credentialsetup', %s, 'SELECT')",
            [source, column],
        ).fetchone()[0]

    assert readable("revealed_at") and not readable("reveal_ciphertext")
    try:
        manage_as_owner("migrate", "workflow", "0008", "--verbosity", "0")
        assert not readable("mode")  # 0009's reverse did revoke the columns it granted
        assert readable("revealed_at")  # and only those
        assert not readable("reveal_ciphertext")
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert readable("mode") and readable("revealed_at")
    assert not readable("reveal_ciphertext")


def test_bbl144_the_workflow_grant_reverse_is_column_scoped():
    """The reverse names the columns it granted and never revokes a whole table (the cause of the old coupling)."""
    import importlib
    import inspect

    grants = importlib.import_module("workflow.migrations.0009_source_role_grants")
    source = inspect.getsource(grants.reverse)
    assert "REVOKE SELECT (" in source and "REVOKE ALL" not in source
    assert "revoke_all" not in inspect.getsource(grants)


# --- the guard -----------------------------------------------------------------------------------------------------


def values(**overrides):
    base = dict(
        CATALYST_PROVISIONING_CREDENTIAL_MODE="one_time_link",
        CATALYST_CUSTODY_WRAPPING_KEY=WRAPPING,
        CATALYST_PROCESS_ROLE="",
    )
    return SimpleNamespace(**{**base, **overrides})


def test_bbl141_the_link_mode_setting_is_accepted_only_with_a_valid_wrapping_key(
    settings, monkeypatch
):
    """bbl.14.4 made the mode selectable; the wrapping-key check is what still guards it."""
    assert "one_time_link" in guards.CREDENTIAL_MODES
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    settings.CATALYST_CUSTODY_WRAPPING_KEY = WRAPPING
    monkeypatch.setitem(runtime._declared, "kind", "web")
    found = guards.provisioning_problems(settings, {})
    assert not any("CREDENTIAL_MODE" in p for p in found), found
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "emailed"
    found = guards.provisioning_problems(settings, {})
    assert any(
        "must be set_your_own, one_time_password or one_time_link" in p for p in found
    ), found


@pytest.mark.parametrize("kind", ["web", "worker"])
@pytest.mark.parametrize(
    "key,expected",
    [
        ("", "needs CATALYST_CUSTODY_WRAPPING_KEY"),
        ("zz" * 32, "valid CATALYST_CUSTODY_WRAPPING_KEY"),
        ("ab" * 31, "valid CATALYST_CUSTODY_WRAPPING_KEY"),
        ("AB" * 32, "valid CATALYST_CUSTODY_WRAPPING_KEY"),
    ],
)
def test_bbl141_a_web_or_worker_in_link_mode_needs_a_valid_wrapping_key(
    kind, key, expected
):
    found = guards.link_mode_problems(values(CATALYST_CUSTODY_WRAPPING_KEY=key), kind)
    assert len(found) == 1 and expected in found[0], found
    assert key not in found[0] or key == ""  # a key value is never echoed


def test_bbl141_the_link_mode_check_passes_with_a_key_and_ignores_other_modes_and_processes():
    assert guards.link_mode_problems(values(), "web") == []
    assert guards.link_mode_problems(values(), "worker") == []
    for mode in ("set_your_own", "one_time_password"):
        assert (
            guards.link_mode_problems(
                values(
                    CATALYST_PROVISIONING_CREDENTIAL_MODE=mode,
                    CATALYST_CUSTODY_WRAPPING_KEY="",
                ),
                "web",
            )
            == []
        )
    for kind in ("management", "reconcile", "source"):
        assert (
            guards.link_mode_problems(values(CATALYST_CUSTODY_WRAPPING_KEY=""), kind)
            == []
        )
    assert (
        guards.link_mode_problems(
            values(CATALYST_CUSTODY_WRAPPING_KEY="", CATALYST_PROCESS_ROLE="fetcher"),
            "worker",
        )
        == []
    )


def test_bbl141_the_link_mode_check_is_wired_into_the_provisioning_guard(
    settings, monkeypatch
):
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    settings.CATALYST_CUSTODY_WRAPPING_KEY = ""
    monkeypatch.setitem(runtime._declared, "kind", "worker")
    found = guards.provisioning_problems(settings, {})
    assert any("needs CATALYST_CUSTODY_WRAPPING_KEY" in p for p in found), found
    monkeypatch.setitem(runtime._declared, "kind", "web")
    assert any(
        "needs CATALYST_CUSTODY_WRAPPING_KEY" in p
        for p in guards.provisioning_problems(settings, {})
    )


# --- the password-bearing path refuses a link series --------------------------------------------------------------


def link_series_for(otp, monkeypatch):
    """An approved mailbox whose own one-time-password series is cancelled and replaced, by direct insert (open_setup
    refuses the mode), by a link series with no token: what a later slice's opener would leave."""
    password_template(otp)
    enqueue = core.enqueue
    held = (credentials.INVITE, credentials.OTP_WELCOME)
    monkeypatch.setattr(
        core,
        "enqueue",
        lambda kind, request, key, **kw: enqueue(
            kind,
            request,
            key,
            **({**kw, "due_in": timedelta(days=1)} if kind in held else kw),
        ),
    )
    app, request = approved(otp, monkeypatch)
    run_worker()
    monkeypatch.setattr(core, "enqueue", enqueue)
    first = CredentialSetup.objects.get(request=request)
    update(first, state="cancelled")
    link = CredentialSetup.objects.create(
        request=request,
        series=1,
        recipient=first.recipient,
        mode="one_time_link",
    )
    return app, request, link


def test_bbl141_a_link_series_never_takes_the_plaintext_password_welcome(
    otp, monkeypatch
):
    """bbl.14.3 moved this from "refused as nothing to send" to its real rule: a link series takes the worker round,
    but only with the link welcome. With the password welcome approved and no link version, the handler cancels the
    series before it sets a password or sends anything, so the plaintext welcome can never stand in for the link."""
    app, request, link = link_series_for(otp, monkeypatch)
    welcome_ref = f"otp_welcome:{link.public_id}:1"
    core.enqueue(credentials.OTP_WELCOME, request, welcome_ref)
    calls_before = len(otp.stub.calls)
    mails_before = len(mail.outbox)
    run_worker()
    action = PendingAction.objects.get(
        kind=credentials.OTP_WELCOME,
        idempotency_key=welcome_ref,  # gitleaks:allow (a synthetic action reference)
    )
    assert (action.status, action.last_error) == (
        "done",
        "no_approved_link_welcome_template",
    )
    assert (
        len(otp.stub.calls) == calls_before
    )  # no password was set and the host was not called
    assert len(mail.outbox) == mails_before
    assert CredentialSetup.objects.get(pk=link.pk).state == "cancelled"


def test_bbl141_a_setting_that_names_no_mode_opens_no_series_and_tells_staff(
    otp, monkeypatch, settings
):
    """The start-up guard refuses an unknown setting; if one reached open_setup anyway it fails closed."""
    password_template(otp)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "emailed"
    app, request = approved(otp, monkeypatch)
    run_worker()
    assert not CredentialSetup.objects.filter(request=request).exists()
    assert not PendingAction.objects.filter(
        kind__in=(credentials.INVITE, credentials.OTP_WELCOME)
    ).exists()
    assert "PATCH" not in {m for m, _ in otp.stub.calls}  # no password was set
    assert StaffItem.objects.filter(
        reason_code=credentials.ITEM_SETUP, application=app
    ).exists()


def test_bbl144_opening_a_series_in_link_mode_routes_it_to_the_worker_round_never_the_invitation(
    otp, monkeypatch, settings
):
    password_template(otp)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    app, request = approved(otp, monkeypatch)
    run_worker()
    row = CredentialSetup.objects.get(request=request)
    assert row.mode == "one_time_link"
    kinds = set(
        PendingAction.objects.filter(
            idempotency_key__contains=str(row.public_id)
        ).values_list("kind", flat=True)
    )
    assert credentials.OTP_WELCOME in kinds and credentials.INVITE not in kinds


@pytest.mark.parametrize("mode", ["set_your_own", "one_time_password"])
def test_bbl141_the_two_released_modes_still_open_a_series(
    otp, monkeypatch, settings, mode
):
    password_template(otp)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = mode
    app, request = approved(otp, monkeypatch)
    run_worker()
    assert CredentialSetup.objects.get(request=request).mode == mode


# --- the worker start-up -------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_bbl141_the_worker_refuses_to_start_in_link_mode_without_a_valid_wrapping_key(
    settings,
):
    """The start-up guards ran before the worker declared its kind, so the command re-checks after declaring it."""
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    for key in ("", "not-a-key"):
        settings.CATALYST_CUSTODY_WRAPPING_KEY = key
        with pytest.raises(CommandError, match="CATALYST_CUSTODY_WRAPPING_KEY"):
            call_command("run_worker", "--exit-when-idle")
    assert runtime.process_kind() == "worker"  # it got as far as declaring itself


# --- erasure ------------------------------------------------------------------------------------------------------


def test_bbl141_the_erase_function_refuses_a_subject_with_a_sealed_password_and_the_replay_does_not():
    existing = {"provisioning_credentialsetup": {"reveal_ciphertext", "request_id"}}
    assert "CE012" in catalog.erase_sql("'retention'", existing)
    assert "CE012" not in catalog.erase_sql("'retention'", existing, replay=True)
    assert "CE012" not in catalog.erase_sql(
        "'retention'", {}
    )  # a schema before 0011 has no such column
    assert catalog.REFUSALS["CE012"] == "credential_link_outstanding"


def test_bbl141_erasure_waits_for_an_outstanding_link_series_and_proceeds_once_it_is_superseded(
    privileged_reset, decided
):
    app = subject(
        email="link-erase@example.test", name="Other Example"
    )  # withdrawn: otherwise erasable
    reservation = AddressReservation.objects.create(
        application=app,
        local_part="link.erase",
        domain="example.test",
        basis="naming_rule",
    )
    request = ProvisioningRequest.objects.create(
        application=app,
        reservation=reservation,
        method="api",
        quota_mb=1,
        send_limit=1,
        prerequisite_digest="0" * 64,
    )
    token = secrets.token_urlsafe(32)
    row = CredentialSetup.objects.create(
        request=request,
        series=0,
        recipient="link-erase@example.test",
        mode="one_time_link",
        state="invited",
        token_sha256=sha(token),
        expires_at=timezone.now() + timedelta(hours=1),
        reveal_ciphertext=blob(1),
    )
    with pytest.raises(service.Refused, match="credential_link_outstanding"):
        erase(privileged_reset, app.public_ref)
    assert stored(row) == blob(1)  # refused: nothing changed
    update(
        row, state="superseded"
    )  # what closure and the restore review do; the trigger nulls the secret
    assert stored(row) is None
    assert erase(privileged_reset, app.public_ref).status == "erased"


# --- custody key rotation -----------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_bbl141_rotation_refuses_while_a_link_series_holds_a_sealed_password(
    custody, settings
):
    """bbl.14: a link series is sealed under a key derived from the wrapping key, which a rotation changes."""
    kept = documents(1)
    link = setup_row(state="invited", ciphertext=blob(1))
    old = keystore.wrapping_key()
    settings.CATALYST_CUSTODY_NEXT_WRAPPING_KEY = secrets.token_hex(32)
    code, report = command("catalyst_custody_keys", "--rotate", "--expect-head", head())
    assert code == 1 and report["refused"] == "link_series_outstanding", report
    assert wrapped_ids(kept[0].envelope.key_ref) == {
        keystore.wrapping_key_id(old)
    }  # nothing was rewrapped
    assert not [
        e for e in journal.read() if e.kind == "custody_rotation"
    ]  # not even a prepare entry
    assert stored(link) == blob(1)  # and the series is untouched


@pytest.mark.django_db
def test_bbl141_rotation_with_the_flag_supersedes_the_series_and_prints_only_their_count(
    custody, settings
):
    kept = documents(2)
    links = [
        setup_row(state="invited", ciphertext=blob(1)),
        setup_row(state="presented", ciphertext=blob(2)),
    ]
    already_done = setup_row(state="completed", completed_at=timezone.now())
    settings.CATALYST_CUSTODY_NEXT_WRAPPING_KEY = secrets.token_hex(32)
    code, report = command(
        "catalyst_custody_keys",
        "--rotate",
        "--supersede-link-series",
        "--expect-head",
        head(),
    )
    assert code == 0, report
    assert report["link_series_superseded"] == 2 and report["rewrapped"] == 4
    assert all(
        CredentialSetup.objects.get(pk=link.pk).state == "superseded" for link in links
    )
    assert all(
        stored(link) is None for link in links
    )  # the database destroyed the ciphertext on that state change
    assert (
        CredentialSetup.objects.get(pk=already_done.pk).state == "completed"
    )  # a settled series is not touched
    assert all(
        keystore.wrapping_key_id(
            bytes.fromhex(settings.CATALYST_CUSTODY_NEXT_WRAPPING_KEY)
        )
        in wrapped_ids(d.envelope.key_ref)
        for d in kept
    )
    assert set(report) >= {"link_series_superseded"} and not any(
        isinstance(v, str) and ("@" in v or "example.test" in v)
        for v in report.values()
    )
    # bbl.14.4: each superseded series ends visibly, in the rotation's own transaction: the history records why (a code,
    # never a value) and one staff item per request tells staff to reissue; the settled series gets neither.
    for link in links:
        row = CredentialSetup.objects.select_related("request__application").get(
            pk=link.pk
        )
        events = row.request.application.events.filter(
            kind="provisioning_setup_superseded"
        )
        assert [e.data for e in events] == [
            {
                "request": str(row.request.public_id),
                "series": row.series,
                "code": "custody_key_rotated",
            }
        ]
        assert events.get().actor_ref == "owner_command:catalyst_custody_keys"
        assert (
            StaffItem.objects.filter(
                application=row.request.application,
                reason_code=credentials.ITEM_SETUP,
                status="open",
            ).count()
            == 1
        )
    settled = CredentialSetup.objects.select_related("request__application").get(
        pk=already_done.pk
    )
    assert not settled.request.application.events.filter(
        kind="provisioning_setup_superseded"
    ).exists()
    assert not StaffItem.objects.filter(
        application=settled.request.application
    ).exists()


@pytest.mark.django_db
def test_bbl141_a_rotation_that_fails_part_way_supersedes_no_link_series(
    custody, settings, monkeypatch
):
    documents(1)
    link = setup_row(state="invited", ciphertext=blob(1))
    settings.CATALYST_CUSTODY_NEXT_WRAPPING_KEY = secrets.token_hex(32)

    def crash(*args, **kwargs):
        raise KeyboardInterrupt  # the operator's terminal closed mid-run

    monkeypatch.setattr(keystore, "_replace", crash)
    with pytest.raises(KeyboardInterrupt):
        command(
            "catalyst_custody_keys",
            "--rotate",
            "--supersede-link-series",
            "--expect-head",
            head(),
        )
    assert CredentialSetup.objects.get(pk=link.pk).state == "invited" and stored(
        link
    ) == blob(1)
    row = CredentialSetup.objects.select_related("request__application").get(pk=link.pk)
    assert not row.request.application.events.filter(
        kind="provisioning_setup_superseded"
    ).exists()  # the events and items roll back with the supersede
    assert not StaffItem.objects.filter(application=row.request.application).exists()


@pytest.mark.django_db
def test_bbl144_rotation_locks_application_and_request_before_the_series_and_skips_one_revealed_meanwhile(
    custody, settings, monkeypatch
):
    """The rotation takes the reveal's lock order (application, request, then the series row) for every candidate, and
    the supersede is guarded by state: a series that a reveal completed between the unlocked read and the update is left
    completed, is not counted, and does not abort the rotation."""
    from provisioning import core

    documents(1)
    taken = setup_row(state="invited", ciphertext=blob(1))
    revealed_meanwhile = setup_row(state="presented", ciphertext=blob(2))
    settings.CATALYST_CUSTODY_NEXT_WRAPPING_KEY = secrets.token_hex(32)
    real_lock = core.lock
    order = []

    def lock_then_reveal(application_pk, request_pk=None):
        found = real_lock(application_pk, request_pk)
        order.append(request_pk)
        if request_pk == revealed_meanwhile.request_id:
            # What a concurrent reveal's committed transaction leaves: the series completed, the ciphertext destroyed.
            assert (
                CredentialSetup.objects.filter(pk=revealed_meanwhile.pk).update(
                    state="completed", completed_at=Now(), revealed_at=Now()
                )
                == 1
            )
        return found

    monkeypatch.setattr(core, "lock", lock_then_reveal)
    code, report = command(
        "catalyst_custody_keys",
        "--rotate",
        "--supersede-link-series",
        "--expect-head",
        head(),
    )
    assert code == 0, report
    assert sorted(order) == sorted([taken.request_id, revealed_meanwhile.request_id])
    assert report["link_series_superseded"] == 1
    assert CredentialSetup.objects.get(pk=taken.pk).state == "superseded"
    assert CredentialSetup.objects.get(pk=revealed_meanwhile.pk).state == "completed"
    for row, count in ((taken, 1), (revealed_meanwhile, 0)):
        application = CredentialSetup.objects.get(pk=row.pk).request.application
        assert (
            application.events.filter(kind="provisioning_setup_superseded").count()
            == count
        )
        assert (
            StaffItem.objects.filter(
                application=application, reason_code=credentials.ITEM_SETUP
            ).count()
            == count
        )


@pytest.mark.django_db
def test_bbl141_the_supersede_flag_is_only_for_a_rotation(custody):
    code, report = command(
        "catalyst_custody_keys", "--status", "--supersede-link-series"
    )
    assert code == 1 and report["refused"] == "supersede_link_series_needs_rotate"
