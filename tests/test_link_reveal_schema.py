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
from django.db import DatabaseError, transaction
from django.db.models.functions import Now
from django.utils import timezone
from psycopg import errors

from applications.models import Application
from config import guards, runtime
from erasure import catalog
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
from tests.test_parity_mxroute import mx  # noqa: F401
from workflow.models import PendingAction

PASSWORD = "Synthetic-Pass-0042x"  # gitleaks:allow (synthetic; never a real credential)
WRAPPING = "ab" * 31 + "cd"  # 64 lower-case hex, synthetic
OTHER_WRAPPING = "12" * 31 + "ef"
LINK_STATES = ("invited", "presented")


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
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=token + "x", public_id=pid, token_sha256=digest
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
    # The row's token hash was replaced (a reissue): the old ciphertext does not authenticate against the new hash.
    assert (
        code_of(
            lambda: reveal.open_sealed(
                blob, token=token, public_id=pid, token_sha256=sha("another")
            )
        )
        == "reveal_decrypt_failed"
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
    alone with no token."""
    blob, token, pid, digest = sealed()
    for guess in (digest, digest[:43], str(pid), "", WRAPPING):
        code = code_of(
            lambda: reveal.open_sealed(
                blob, token=guess, public_id=pid, token_sha256=digest
            )
        )
        assert code in ("reveal_decrypt_failed", "reveal_key_unavailable")
    assert PASSWORD not in repr(blob)


def test_bbl141_unusable_inputs_to_seal_are_refused_without_echoing_them(wrapping):
    token, pid = "t" * 40, uuid.uuid4()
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
                PASSWORD, token="", public_id=pid, token_sha256=sha(token)
            )
        )
        == "reveal_key_unavailable"
    )
    assert (
        code_of(
            lambda: reveal.seal(
                PASSWORD, token=token, public_id=pid, token_sha256="short"
            )
        )
        == "reveal_key_unavailable"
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


def test_bbl141_migration_0011_reverses_to_0010_and_returns(privileged_reset):
    owner = privileged_reset.connect("owner", autocommit=True)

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
    branches = len(catalog.BRANCH_PATTERN.findall(before))
    try:
        manage_as_owner("migrate", "provisioning", "0010", "--verbosity", "0")
        assert not {"reveal_ciphertext", "revealed_at"} & columns()
        earlier = body()
        assert "reveal_ciphertext" not in earlier and "NEW.mode" in earlier
        assert len(catalog.BRANCH_PATTERN.findall(earlier)) == branches
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert {"reveal_ciphertext", "revealed_at"} <= columns()
    assert body() == before


# --- the guard -----------------------------------------------------------------------------------------------------


def values(**overrides):
    base = dict(
        CATALYST_PROVISIONING_CREDENTIAL_MODE="one_time_link",
        CATALYST_CUSTODY_WRAPPING_KEY=WRAPPING,
        CATALYST_PROCESS_ROLE="",
    )
    return SimpleNamespace(**{**base, **overrides})


def test_bbl141_the_link_mode_setting_is_still_refused_this_slice(
    settings, monkeypatch
):
    assert "one_time_link" not in guards.CREDENTIAL_MODES
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = "one_time_link"
    settings.CATALYST_CUSTODY_WRAPPING_KEY = WRAPPING
    found = guards.provisioning_problems(settings, {})
    assert any("must be set_your_own or one_time_password" in p for p in found), found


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


def test_bbl141_a_link_series_never_takes_the_plaintext_password_welcome(
    otp, monkeypatch, settings, wrapping
):
    """Even if a one-time-password welcome action were queued for a link series, the handler refuses it before it
    sets a password or sends anything: the check is equality with the one-time-password mode, not 'a worker mode'."""
    password_template(otp)
    enqueue = core.enqueue

    def hold_invitation(kind, request, key, **kwargs):
        if kind in (credentials.INVITE, credentials.OTP_WELCOME):
            kwargs["due_in"] = timedelta(days=1)
        return enqueue(kind, request, key, **kwargs)

    monkeypatch.setattr(core, "enqueue", hold_invitation)
    settings.CATALYST_PROVISIONING_CREDENTIAL_MODE = (
        "one_time_link"  # past the start-up guard, which tests skip
    )
    app, request = approved(otp, monkeypatch)
    run_worker()
    setup = CredentialSetup.objects.get(request=request)
    assert (setup.mode, setup.state) == ("one_time_link", "invitation_pending")
    monkeypatch.setattr(core, "enqueue", enqueue)
    action = core.enqueue(
        credentials.OTP_WELCOME, request, f"otp_welcome:{setup.public_id}:0"
    )
    calls_before = len(otp.stub.calls)
    mails_before = len(mail.outbox)
    run_worker()
    action = PendingAction.objects.get(kind=credentials.OTP_WELCOME)
    assert (action.status, action.last_error) == ("done", "nothing_to_send")
    assert (
        len(otp.stub.calls) == calls_before
    )  # no password was set and the host was not called
    assert len(mail.outbox) == mails_before
    assert CredentialSetup.objects.get(pk=setup.pk).state == "invitation_pending"
