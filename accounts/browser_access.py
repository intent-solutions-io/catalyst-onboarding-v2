"""Staff-only, owner-prepared activation and MFA-preserving password recovery."""

import base64
import io
import logging
import time
import uuid
from datetime import timedelta

import segno
from django.conf import settings
from django.contrib.auth import get_user_model, logout
from django.contrib.auth.forms import SetPasswordForm
from django.core.mail import EmailMessage
from django.db import transaction
from django.http import Http404
from django.shortcuts import render
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.timezone import now
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from applications.identity import email_key
from workflow import ledger
from workflow.models import PendingAction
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


def mailbox_unique(user, address):
    """Check even inactive owners and equivalent spellings before binding or use."""
    key = email_key(address)
    for other in (
        get_user_model()
        .objects.exclude(pk=user.pk)
        .exclude(email="")
        .values_list("email", flat=True)
    ):
        try:
            if email_key(other) == key:
                return False
        except ValueError:
            continue
    return True


def ready_device(user):
    if not user or not user.email or not mailbox_unique(user, user.email):
        return None
    device = device_for(user)
    if not device or not device.name.startswith("activation-"):
        return None
    if user.has_usable_password():
        return device if device.last_t >= 0 else None
    return device if fresh(device) and device.name == invitation_name(user) else None


def challenge(user, device, nonce, expiry):
    # The ledger holds neither the secret nor a usable code. A changed account or
    # authenticator invalidates the dispatch as well as the browser session.
    state = f"{nonce}:{expiry}:{binding(user)}:{device.pk}"
    tag = salted_hmac("staff-mail-action-v1", state, algorithm="sha256").hexdigest()
    bits = salted_hmac("staff-mail-code-v1", state, algorithm="sha256").digest()
    return f"{user.pk}:{expiry}:{tag}", "".join(
        ALPHABET[b % len(ALPHABET)] for b in bits[:12]
    )


def send_code(request, username):
    request.session.flush()
    user = eligible().filter(username=username).first()
    device = ready_device(user)
    if not device:
        return
    setup = not user.has_usable_password()
    nonce = uuid.uuid4()
    expiry = int(time.time()) + 600
    ref, code = challenge(user, device, nonce, expiry)
    PendingAction.objects.create(
        kind=StaffVerification.kind,
        subject_type="staff_verification",
        subject_id=nonce,
        input_ref=ref,
        idempotency_key=f"staff_verification:{nonce}",
        max_attempts=1,
    )
    request.session[KEY] = {
        "user": user.pk,
        "version": binding(user),
        "device": device.pk,
        "until": expiry,
        "setup": setup,
        "proof": salted_hmac("staff-email-code", code).hexdigest(),
    }


class StaffVerification:
    """One worker attempt. Never retry an ambiguous SMTP outcome."""

    kind = "staff_verification"
    redeliverable = False
    automated = True

    def lock_subject(self, claim):
        # Subject is the request nonce itself, fenced by the ledger.
        pass

    def record(self, claim, kind, data):
        logger.warning("Staff verification action=%s outcome=%s", claim.id, kind)

    def run(self, claim):
        with transaction.atomic():
            ledger.fence(claim)
            delivery = self.delivery(claim)
        status = PendingAction.Status.CANCELLED
        if delivery:
            recipient, purpose, code = delivery
            message = EmailMessage(
                "Catalyst private staff verification",
                f"Use this code to {purpose} in the same browser within 10 minutes of requesting it.\n\n{code}\n\n"
                "Never share this code. If you did not request it, ignore this message and contact the owner.",
                from_header(),
                [recipient],
                reply_to=reply_to(),
            )
            try:
                sent = message.send()
            except Exception:
                sent = 0
            status = (
                PendingAction.Status.DONE
                if sent == 1
                else PendingAction.Status.UNCERTAIN
            )
        if ledger.finish(claim, self, status=status):
            logger.info("Staff verification action=%s outcome=%s", claim.id, status)

    def delivery(self, claim):
        if (
            not settings.CATALYST_BROWSER_ACCESS
            or claim.subject_type != self.kind
            or claim.attempt != 1
            or claim.max_attempts != 1
        ):
            return None
        uid, expiry, _ = claim.input_ref.split(":")
        if int(expiry) <= time.time():
            return None
        user = eligible().select_for_update().filter(pk=int(uid)).first()
        device = ready_device(user)
        if not device:
            return None
        ref, code = challenge(user, device, claim.subject_id, int(expiry))
        if not constant_time_compare(ref, claim.input_ref):
            return None
        purpose = (
            "reset your staff password"
            if user.has_usable_password()
            else "activate your staff account"
        )
        return user.email, purpose, code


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
    if not user or (
        not change and (not user.email or not mailbox_unique(user, user.email))
    ):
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
            if (
                user
                and user.email
                and mailbox_unique(user, user.email)
                and binding(user) == state["version"]
            ):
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
