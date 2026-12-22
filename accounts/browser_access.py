"""Staff-only, owner-prepared activation and MFA-preserving password recovery."""

import base64
import io
import logging
import time
from datetime import timedelta

import segno
from django.conf import settings
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.forms import SetPasswordForm
from django.core.mail import EmailMessage
from django.db import transaction
from django.http import Http404
from django.shortcuts import render
from django.utils.crypto import constant_time_compare, get_random_string, salted_hmac
from django.utils.timezone import now
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from config import authority, throttle
from config.client_identity import client_identity
from config.mail import from_header, reply_to

logger = logging.getLogger("accounts.staff_access")
KEY = "staff_browser_proof"
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def eligible():
    return (
        get_user_model()
        .objects.filter(
            is_active=True, is_staff=True, is_superuser=False, is_runtime_agent=False
        )
        .exclude(username=authority.AGENT_USERNAME)
    )


def binding(user):
    return salted_hmac(
        "staff-account-v1",
        repr((user.pk, user.username, user.password, user.email, user.last_login)),
        algorithm="sha256",
    ).hexdigest()


def invitation_name(user):
    return "activation-" + binding(user)[:48]


def device_for(user):
    return TOTPDevice.objects.filter(user=user, confirmed=True).first()


def selected_device(user, factor):
    model = {"authenticator": TOTPDevice, "recovery": StaticDevice}.get(factor)
    if model is None:
        return None
    return model.objects.select_for_update().filter(user=user, confirmed=True).first()


def fresh(device):
    return (
        device
        and device.created_at > now() - timedelta(minutes=30)
        and device.last_t < 0
    )


def send_code(request, username):
    request.session.flush()
    user = eligible().filter(username=username).exclude(email="").first()
    if not user:
        return
    device = device_for(user)
    if not device or not device.name.startswith("activation-"):
        return
    setup = not user.has_usable_password()
    if not setup and device.last_t < 0:
        return
    if setup and (not fresh(device) or device.name != invitation_name(user)):
        return
    code = get_random_string(12, ALPHABET)
    purpose = "activate your staff account" if setup else "reset your staff password"
    mail = EmailMessage(
        "Catalyst private staff verification",
        f"Use this code to {purpose} in the same browser within 10 minutes.\n\n{code}\n\n"
        "Never share this code. If you did not request it, ignore this message and contact the owner.",
        from_header(),
        [user.email],
        reply_to=reply_to(),
    )
    try:
        if mail.send() != 1:
            return
    except Exception:
        logger.warning("Staff verification delivery not confirmed account=%s", user.pk)
        return
    request.session[KEY] = {
        "user": user.pk,
        "version": binding(user),
        "device": device.pk,
        "until": time.time() + 600,
        "setup": setup,
        "proof": salted_hmac("staff-email-code", code).hexdigest(),
    }
    logger.info("Staff verification accepted account=%s", user.pk)


def page(request, stage, **context):
    return render(request, "accounts/access.html", {"stage": stage, **context})


def invalid(request):
    request.session.pop(KEY, None)
    return page(
        request,
        "start",
        error="This request is invalid or expired. Start again or contact the owner.",
    )


def qr(device):
    raw = io.BytesIO()
    segno.make_qr(device.config_url).save(raw, kind="png", scale=5)
    return {
        "image": base64.b64encode(raw.getvalue()).decode(),
        "manual": base64.b32encode(device.bin_key).decode().rstrip("="),
    }


@transaction.atomic
def finish(request, change):
    state = request.session.get(KEY, {})
    if not change and state.get("until", 0) <= time.time():
        return invalid(request)
    user = (
        eligible()
        .select_for_update()
        .filter(pk=request.user.pk if change else state.get("user"))
        .first()
    )
    if not user:
        return invalid(request)
    device = device_for(user)
    if not device:
        return invalid(request)
    setup = not change and state.get("setup")
    if change:
        from django.contrib.auth.hashers import check_password

        if not user.has_usable_password() or not check_password(
            request.POST.get("current", ""), user.password
        ):
            return page(request, "change", error="Check your current password.")
    else:
        if (
            device.pk != state["device"]
            or state["version"] != binding(user)
            or setup == user.has_usable_password()
            or (setup and not fresh(device))
        ):
            return invalid(request)
        if "proof" in state:
            code = request.POST.get("code", "").strip().upper()
            if not constant_time_compare(
                state["proof"], salted_hmac("staff-email-code", code).hexdigest()
            ):
                return page(request, "code", error="Check the code in your email.")
            if setup:
                if device.name != invitation_name(user):
                    return invalid(request)
                # Claim once. Concurrent requests and new mail requests cannot redisplay this key.
                user.set_unusable_password()
                user.save(update_fields=["password"])
                state["version"] = binding(user)
            state.pop("proof")
            request.session.cycle_key()
            request.session[KEY] = state
            return page(
                request, "setup" if setup else "reset", **(qr(device) if setup else {})
            )
    stage = "change" if change else ("setup" if setup else "reset")
    form = SetPasswordForm(user, request.POST)
    if not form.is_valid():
        return page(request, stage, errors=form.errors, **(qr(device) if setup else {}))
    token = request.POST.get("otp", "").strip()
    verifier = selected_device(
        user, "authenticator" if setup else request.POST.get("factor")
    )
    if not token or not verifier or not verifier.verify_token(token):
        return page(
            request,
            stage,
            error="Check your authenticator code and try again.",
            **(qr(device) if setup else {}),
        )
    codes = (
        list(
            StaticToken.objects.filter(device__user=user).values_list(
                "token", flat=True
            )
        )
        if setup
        else []
    )
    form.save(commit=False).save(update_fields=["password"])
    logger.warning(
        "Staff password operation complete account=%s mode=%s", user.pk, stage
    )
    logout(request)
    return page(request, "done", codes=codes)


@never_cache
@sensitive_post_parameters()
@csrf_protect
@require_http_methods(["GET", "POST"])
def access(request, change=False):
    if not settings.CATALYST_BROWSER_ACCESS:
        raise Http404
    if change and (
        not request.user.is_authenticated
        or not request.user.is_staff
        or not request.user.is_verified()
    ):
        raise Http404
    if not change and request.user.is_authenticated:
        raise Http404
    if request.method == "GET":
        # Mobile browsers can evict a tab when the user switches to an authenticator.
        state = request.session.get(KEY, {})
        if not change and state.get("until", 0) > time.time():
            if "proof" in state:
                return page(request, "code")
            user = eligible().filter(pk=state["user"]).first()
            if user and binding(user) == state["version"]:
                device = device_for(user)
                if device and device.pk == state["device"]:
                    if (
                        state["setup"]
                        and fresh(device)
                        and not user.has_usable_password()
                    ):
                        return page(request, "setup", **qr(device))
                    if not state["setup"] and user.has_usable_password():
                        return page(request, "reset")
        return page(request, "change" if change else "start")
    username = request.POST.get("username", "").strip()[:150]
    start = not change and request.POST.get("action") == "start"
    try:
        buckets = [("staff-browser", client_identity(request), 30)]
        if start:
            buckets.append(("staff-issue", username, 3))
        else:
            subject = (
                request.user.pk if change else request.session.get(KEY, {}).get("user")
            )
            buckets.append(("staff-proof", str(subject), 12))
        throttle.enforce(request, *buckets, issuance=True, bare=True)
    except throttle.Refused as exc:
        return exc.response
    if start:
        state = request.session.get(KEY, {})
        if "proof" not in state and state.get("until", 0) > time.time():
            from django.shortcuts import redirect

            return redirect("staff_access")
        send_code(request, username)
        return page(request, "code")
    return finish(request, change)
