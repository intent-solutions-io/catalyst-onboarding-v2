"""Private staff self-service against the actual restricted application role."""

import re
import secrets
import pytest
from django.core import mail
from django.test import Client
from django_otp.plugins.otp_static.models import StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from tests.support import manage_as_owner
from workflow import ledger
from workflow.models import PendingAction
from tests.test_outbound import p2, staff  # noqa: F401
from tests.test_staff_two_factor import current_token

URL = "/staff/account/"


@pytest.fixture
def roster(p2, settings):
    settings.CATALYST_BROWSER_ACCESS = True
    settings.CATALYST_STAFF_TWO_FACTOR = True
    settings.CATALYST_CLIENT_IDENTITY = "peer"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    u = staff(p2, "private-reviewer")
    u.set_unusable_password()
    u.save(update_fields=["password"])
    result = manage_as_owner(
        "prepare_staff_activation",
        u.username,
        "--verified-email",
        "review@example.test",
        "--approval-ref",
        "synthetic-review",
    )
    assert "otpauth" not in result.stdout
    u.refresh_from_db()
    return u


def dispatch():
    kind = "staff_verification"
    return ledger.run_one({kind: ledger.handlers()[kind]})


def begin(c, u):
    before = len(mail.outbox)
    r = c.post(URL, {"action": "start", "username": u.username})
    assert r.status_code == 200 and b"Check your email" in r.content
    assert len(mail.outbox) == before
    assert dispatch()
    assert len(mail.outbox) == before + 1
    m = mail.outbox[-1]
    assert m.to == [u.email] and "otpauth" not in m.body
    return re.search(r"\n\n(\w{12})\n\n", m.body)[1]


def activate(c, u):
    code = begin(c, u)
    assert b"Check the code" in c.post(URL, {"code": "wrong"}).content
    r = c.post(URL, {"code": code})
    assert b"data:image/png;base64" in r.content and "no-store" in r["Cache-Control"]
    assert b"data:image" in c.get(URL).content
    assert c.get("/staff/").status_code == 302
    pw = secrets.token_urlsafe(20)
    response = c.post(
        URL,
        {"new_password1": pw, "new_password2": pw, "otp": current_token(u.username)},
    )
    assert b"recovery codes now" in response.content
    u.refresh_from_db()
    assert u.check_password(pw) and "_auth_user_id" not in c.session
    assert b"recovery codes now" not in c.post(URL, {"code": code}).content
    return pw


def test_activate_login_and_protect_device(roster):
    c = Client()
    pw = activate(c, roster)
    d = TOTPDevice.objects.get(user=roster)
    code = StaticToken.objects.get_queryset().filter(device__user=roster).first().token
    assert (
        c.post(
            "/staff/login/",
            {
                "username": roster.username,
                "password": pw,
                "factor": "recovery",
                "otp_token": code,
            },
        ).status_code
        == 302
    )
    assert c.get("/staff/").status_code == 200
    assert not StaticToken.objects.filter(token=code).exists()
    assert TOTPDevice.objects.get(user=roster).pk == d.pk


def test_first_proof_bound_to_browser(roster):
    c = Client()
    code = begin(c, roster)
    assert b"data:image" not in Client().post(URL, {"code": code}).content
    assert b"data:image" in c.post(URL, {"code": code}).content
    assert b"data:image" not in Client().get(URL).content
    assert not roster.has_usable_password()
    assert (
        Client(enforce_csrf_checks=True).post(URL, {"action": "start"}).status_code
        == 403
    )


def test_no_invitation_no_mail(roster, settings):
    c = Client()
    n = len(mail.outbox)
    for name in ["unknown", "catalyst-bob"]:
        assert (
            b"Check your email"
            in c.post(URL, {"action": "start", "username": name}).content
        )
    assert not dispatch()
    assert len(mail.outbox) == n
    settings.CATALYST_BROWSER_ACCESS = False
    assert c.get(URL).status_code == 302


def test_reset_preserves_factor(roster):
    c = Client()
    activate(c, roster)
    d = TOTPDevice.objects.get(user=roster)
    code = begin(c, roster)
    r = c.post(URL, {"code": code})
    assert b"New password" in r.content and b"data:image" not in r.content
    pw = secrets.token_urlsafe(25)
    before = roster.password
    data = {"new_password1": pw, "new_password2": pw}
    c.post(URL, data)
    roster.refresh_from_db()
    assert roster.password == before
    recovery = StaticToken.objects.filter(device__user=roster).first().token
    r = c.post(URL, {**data, "otp": recovery, "factor": "recovery"})
    roster.refresh_from_db()
    assert roster.check_password(pw)
    assert TOTPDevice.objects.get(user=roster).key == d.key
    assert not StaticToken.objects.filter(token=recovery).exists()
    assert "_auth_user_id" not in c.session


def test_expiry_and_wrong_host(roster, settings):
    c = Client()
    code = begin(c, roster)
    session = c.session
    session["staff_browser_proof"]["until"] = 0
    session.save()
    assert b"data:image" not in c.post(URL, {"code": code}).content
    settings.CATALYST_STAFF_HOST = "staff.example.test"
    assert c.get(URL).status_code == 404


def test_change_requires_fresh_factor_and_password(roster):
    c = Client()
    pw = activate(c, roster)
    codes = list(
        StaticToken.objects.filter(device__user=roster).values_list("token", flat=True)
    )
    assert (
        c.post(
            "/staff/login/",
            {
                "username": roster.username,
                "password": pw,
                "otp_token": codes[0],
                "factor": "recovery",
            },
        ).status_code
        == 302
    )
    url = "/staff/account/change/"
    assert c.get(url).status_code == 200
    new = secrets.token_urlsafe(20)
    fields = {
        "current": "wrong",
        "new_password1": new,
        "new_password2": new,
        "otp": codes[1],
        "factor": "recovery",
    }
    assert b"Check your current password" in c.post(url, fields).content
    fields["current"] = pw
    assert b"ready to sign in" in c.post(url, fields).content
    roster.refresh_from_db()
    assert roster.check_password(new)
    assert not StaticToken.objects.filter(token=codes[1]).exists()
    assert "_auth_user_id" not in c.session


def test_parallel_invitations_cannot_share_enrollment(roster):
    first, other = Client(), Client()
    a, b = begin(first, roster), begin(other, roster)
    assert b"data:image" in first.post(URL, {"code": a}).content
    assert b"data:image" not in other.post(URL, {"code": b}).content
    assert len(mail.outbox) == 2
    other.post(URL, {"action": "start", "username": roster.username})
    assert len(mail.outbox) == 2
    roster.refresh_from_db()
    assert not roster.has_usable_password()


def test_refuse_reenrollment_and_otp_bypass(roster):
    c = Client()
    d = TOTPDevice.objects.get(user=roster)
    with pytest.raises(AssertionError, match="First enrollment refused"):
        manage_as_owner(
            "prepare_staff_activation",
            roster.username,
            "--verified-email",
            roster.email,
            "--approval-ref",
            "repeat-test",
        )
    code = begin(c, roster)
    c.post(URL, {"code": code})
    pw = secrets.token_urlsafe(24)
    recovery = StaticToken.objects.filter(device__user=roster).first()
    r = c.post(
        URL,
        {
            "new_password1": pw,
            "new_password2": pw,
            "otp": recovery.token,
            "factor": "recovery",
        },
    )
    assert b"recovery codes now" not in r.content
    roster.refresh_from_db()
    assert (
        not roster.has_usable_password()
        and TOTPDevice.objects.get(user=roster).key == d.key
    )
    assert StaticToken.objects.filter(pk=recovery.pk).exists()


def test_disabled_user_cannot_finish(roster):
    c = Client()
    code = begin(c, roster)
    c.post(URL, {"code": code})
    # Simulate loss of eligibility without modifying the roster through the application role.
    from unittest.mock import patch

    with patch(
        "accounts.browser_access.eligible", return_value=type(roster).objects.none()
    ):
        assert b"invalid or expired" in c.post(URL, {}).content
    assert not roster.has_usable_password()


def test_worker_mail_boundary(roster, settings):
    from unittest.mock import patch
    from pathlib import Path
    import json

    text = Path("deploy/production/compose.yaml").read_text()
    services = json.loads(text[text.index("{") :])["services"]
    web, worker = (services[name]["environment"] for name in ("web", "worker"))
    assert "CATALYST_MAIL_HOST" not in web and "CATALYST_MAIL_HOST" in worker
    assert worker["CATALYST_BROWSER_ACCESS"] == web["CATALYST_BROWSER_ACCESS"]
    c = Client()
    with patch(
        "django.core.mail.EmailMessage.send",
        side_effect=AssertionError("web cannot send"),
    ) as send:
        c.post(URL, {"action": "start", "username": roster.username})
        send.assert_not_called()
    a = PendingAction.objects.get(kind="staff_verification")
    assert a.max_attempts == 1 and roster.email not in a.input_ref
    with patch("django.core.mail.EmailMessage.send", side_effect=TimeoutError):
        assert dispatch()
    a.refresh_from_db()
    assert a.status == "uncertain" and not dispatch()
    assert not mail.outbox
    c.post(URL, {"action": "start", "username": roster.username})
    settings.CATALYST_BROWSER_ACCESS = False
    assert dispatch()
    assert not mail.outbox


def test_concurrent_staff_mailbox(p2):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import connection

    names = ["staff-first", "staff-second"]
    for name in names:
        u = staff(p2, name)
        u.set_unusable_password()
        u.save(update_fields=["password"])
    gate = Barrier(2)
    database = connection.settings_dict["NAME"]

    def prepare(i):
        assert connection.settings_dict["NAME"] == database
        gate.wait(timeout=10)
        try:
            manage_as_owner(
                "prepare_staff_activation",
                names[i],
                "--verified-email",
                ("Shared@example.test", "shared@example.test")[i],
                "--approval-ref",
                "synthetic-race",
            )
        except AssertionError as exc:
            assert "First enrollment refused" in str(exc)
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(prepare, range(2))) == [False, True]
    assert TOTPDevice.objects.filter(user__username__in=names).count() == 1


def test_duplicate_after_issuance(roster, p2):
    c = Client()
    code = begin(c, roster)
    peer = staff(p2, "other-staff")
    with p2.committed.connect("owner", autocommit=True) as owner:
        owner.execute(
            "UPDATE accounts_user SET email=%s WHERE id=%s",
            [roster.email.upper(), peer.pk],
        )
    assert b"data:image" not in c.post(URL, {"code": code}).content
    c.post(URL, {"action": "start", "username": roster.username})
    assert not dispatch()
