"""The applicant's set-your-own-password page (023 sections 11.5 and 11.8; 5B.2) and the reveal page (bbl.14.4).

GET shows the form and never consumes the token. POST commits. Every refusal is the same page (an unknown, used,
expired, cancelled or superseded link cannot be told apart). The password field is never re-rendered, nothing typed is
kept, and the POST parameters are marked sensitive so no error report can show them. Responses under the setup path
are private and same-origin-referrer (`config.redaction`).

One path serves both kinds of link, told apart by the series the token belongs to. A `one_time_link` series' GET only
shows one button (it marks the link presented and decrypts nothing, so a mail scanner's prefetch spends nothing); its
POST (`action=reveal`) shows the worker-set mailbox password once and activates the member (`credentials.reveal_password`).
The password is rendered into that one response and nowhere else: it is not logged, stored in a session, put in a
message or repeated, and the response is private like every response under this path.

The same path also serves a member's password reset link (dy7.11.3, `provisioning.member_reset`): its token belongs to
no credential series. `new_password` and `new_password_sent` are the public page that asks for such a link; its answer is
one fixed page, whatever the address was.

Both pages are limited per client and per token (9kg.29, config.throttle): a burst gets the one 429 page before any
lookup, so an unknown token is refused exactly like a known one; a POST with the store down is refused with the 503
page, a GET is still served. A reset link's page views count per client only (its waiting page reloads itself) and its
choices are counted apart from its views; for a GET of `/setup/<token>/` only the client bucket is counted before the
reset lookup that decides whether the token bucket applies. The page that asks for a reset link has one more bucket, for
everybody together: each of its answers holds a web process for a second.
"""

import logging
import time

from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from config import throttle
from config.client_identity import client_identity

from . import credentials, member_reset

logger = logging.getLogger(__name__)


def _closed(request, status=404):
    return render(request, "provisioning/setup_closed.html", status=status)


def _limited(request, token, scope, *, per_token=True):
    """The throttle for a link page: client and token buckets; writes fail closed, reads open."""
    buckets = [
        (
            f"{scope}-client",
            client_identity(request),
            settings.CATALYST_THROTTLE_LINK_PER_CLIENT,
        )
    ]
    if per_token:
        buckets.append(
            (f"{scope}-token", token, settings.CATALYST_THROTTLE_LINK_PER_TOKEN)
        )
    throttle.enforce(request, *buckets, issuance=request.method == "POST")


def _limited_setup(request, token):
    """The limits of `/setup/<token>/`. The setup links keep theirs. A member reset counts its choices apart, and its
    views by client only, so its waiting page cannot use up the tries. The client bucket is always counted before any
    lookup."""
    if request.method == "POST":
        reset = request.POST.get("action") == RESET_ACTION
        _limited(request, token, "reset-choose" if reset else "setup")
        return
    _limited(request, token, "setup", per_token=False)
    if member_reset.find(token) is None:
        throttle.enforce(
            request,
            ("setup-token", token, settings.CATALYST_THROTTLE_LINK_PER_TOKEN),
            issuance=False,
        )


# Every company address is answered no sooner than this, so the time taken says nothing about who is a member.
RESET_ANSWER_SECONDS = 1.0

REVEAL_ACTION = "reveal"  # the reveal form's one button; the set-your-own form has none
RESET_ACTION = "reset"  # the member reset form (dy7.11.3)


def _reset_form(request, row, *, error="", status=200):
    return render(
        request,
        "provisioning/reset_choose.html",
        {"mailbox": member_reset.mailbox_of(row.request), "error": error},
        status=status,
    )


def _reset_page(request, row):
    """The GET of a reset link. It reads only: a mail scanner opening the link changes nothing."""
    state = member_reset.page_state(row)
    if state == "closed":
        return _closed(request)
    if state == "form":
        error = {
            "rejected": "The mail server didn't accept that password. Nothing has changed. Choose another one.",
            "host_unavailable": "The mail server didn't answer. Nothing has changed. Try again in a few minutes.",
        }.get(row.code, "")
        return _reset_form(request, row, error=error)
    context = {
        "mailbox": member_reset.mailbox_of(row.request),
        "webmail_url": _webmail_url(),
    }
    if state == "waiting":
        context["refresh"] = member_reset.refresh_after(row)
    return render(request, f"provisioning/reset_{state}.html", context)


@sensitive_variables("password", "confirm")
def _reset_choice(request, token):
    row = member_reset.find(token)
    if row is None:
        return _closed(request)
    state = member_reset.page_state(row)
    if state != "closed" and row.state in member_reset.ALREADY_CHOSEN:
        return render(request, "provisioning/reset_already.html", status=409)
    if state != "form":
        return _closed(request)
    password, confirm = (
        request.POST.get("password", ""),
        request.POST.get("confirm", ""),
    )
    error = member_reset.password_error(
        password, confirm, row.request.reservation.local_part
    )
    if error:
        password = confirm = ""
        return _reset_form(request, row, error=error, status=400)
    try:
        outcome = member_reset.choose(token, password)
    except credentials.SetupRefused:
        return _closed(request)
    except member_reset.KeyUnavailable:
        return _reset_form(
            request,
            row,
            error="We can't change your password right now. Nothing has changed. Try again in a few minutes.",
            status=503,
        )
    finally:
        password = confirm = ""
    if outcome == "already":
        return render(request, "provisioning/reset_already.html", status=409)
    # Back to this same page, by a fixed relative address: the web server logs this header, so the link's key must not be
    # in it, and nothing the request claims about its own path can send the member elsewhere.
    response = HttpResponseRedirect("./")
    response.status_code = 303
    return response


def _webmail_url():
    return getattr(settings, "CATALYST_PROVISIONING_WEBMAIL_URL", "") or ""


@sensitive_variables("password")
def _reveal(request, token):
    try:
        password = credentials.reveal_password(token)
    except credentials.SetupRefused:
        return _closed(request)
    try:
        return render(
            request,
            "provisioning/revealed.html",
            {"password": password, "webmail_url": _webmail_url()},
        )
    finally:
        password = ""


@never_cache
@sensitive_variables("password", "confirm")
@sensitive_post_parameters("password", "confirm")
@require_http_methods(["GET", "POST"])
def setup(request, token):
    try:
        _limited_setup(request, token)
    except throttle.Refused as refused:
        return refused.response
    if request.method == "GET":
        found = credentials.live_setup(token)
        if found is not None:
            credentials.mark_presented(found)
            return render(request, "provisioning/setup.html", {"error": ""})
        found = credentials.live_setup(token, link=True)
        if found is None:
            row = member_reset.find(token)
            return _closed(request) if row is None else _reset_page(request, row)
        credentials.mark_presented(
            found
        )  # the page decrypts and consumes nothing: a prefetch is harmless
        return render(request, "provisioning/reveal.html")
    if request.POST.get("action") == REVEAL_ACTION:
        return _reveal(request, token)
    if request.POST.get("action") == RESET_ACTION:
        return _reset_choice(request, token)
    password, confirm = (
        request.POST.get("password", ""),
        request.POST.get("confirm", ""),
    )
    if password != confirm:
        return render(
            request,
            "provisioning/setup.html",
            {"error": "The two entries do not match."},
            status=400,
        )
    try:
        outcome = credentials.set_password(token, password)
    except credentials.SetupRefused:
        return _closed(request)
    finally:
        password = confirm = ""
    if outcome == "retry":
        return render(
            request,
            "provisioning/setup.html",
            {
                "error": "That password was not accepted. Choose another one (8 to 72 characters)."
            },
            status=400,
        )
    response = render(request, "provisioning/setup_done.html")
    return response if isinstance(response, HttpResponse) else HttpResponse(status=200)


@never_cache
@require_http_methods(["GET", "POST"])
def withdraw(request, token):
    """P5-D-8: GET shows what withdrawing means; POST commits. One uniform page for any link that cannot be used."""
    from . import closure

    try:
        _limited(request, token, "withdraw")
    except throttle.Refused as refused:
        return refused.response
    if request.method == "GET":
        if closure.live_withdrawal(token) is None:
            return render(request, "provisioning/link_closed.html", status=404)
        return render(request, "provisioning/withdraw.html")
    if not closure.confirm_withdrawal(token):
        return render(request, "provisioning/link_closed.html", status=404)
    return render(request, "provisioning/withdrawn.html")


@never_cache
@sensitive_variables("address")
@require_http_methods(["GET", "POST"])
def new_password(request):
    """A member asks for a link to choose a new mailbox password. After the throttle, the one thing this page says about
    an address is whether it is in the company domain; every such address gets the same redirect to the same page."""
    posted = request.method == "POST"
    address = request.POST.get("address", "").strip() if posted else ""
    buckets = [
        (
            "reset-client",
            client_identity(request),
            settings.CATALYST_THROTTLE_INTAKE_PER_CLIENT
            if posted
            else settings.CATALYST_THROTTLE_LINK_PER_CLIENT,
        )
    ]
    if posted:
        buckets.append(
            (
                "reset-mailbox",
                address.lower(),
                settings.CATALYST_THROTTLE_INTAKE_PER_ADDRESS,
            )
        )
    try:
        throttle.enforce(request, *buckets, issuance=posted)
    except throttle.Refused as refused:
        return refused.response
    context = {"domain": settings.CATALYST_PROVISIONING_DOMAIN, "error": False}
    if not posted:
        return render(request, "provisioning/reset_request.html", context)
    wanted = member_reset.company_address(address)
    if not wanted:
        return render(
            request,
            "provisioning/reset_request.html",
            {**context, "error": True},
            status=400,
        )
    try:
        # Every answer below holds a web process for a second, and the limits above are per client and per address. One
        # ceiling for the page: a flood from several clients closes this page while it lasts and slows the others for
        # some seconds. Without it, it could hold every web process.
        throttle.enforce(
            request,
            ("reset-page", "all", settings.CATALYST_THROTTLE_LINK_PER_CLIENT),
            issuance=True,
        )
    except throttle.Refused as refused:
        if refused.response.status_code == 429:
            logger.warning("member reset: closed for everybody, page limit reached")
        return refused.response
    started = time.monotonic()
    try:
        member_reset.request_reset(wanted)
    except (
        Exception
    ) as exc:  # the same answer for everybody; the address is never logged
        logger.error("member reset request raised %s", type(exc).__name__)
    time.sleep(max(0.0, RESET_ANSWER_SECONDS - (time.monotonic() - started)))
    response = HttpResponseRedirect("sent/")
    response.status_code = 303
    return response


@never_cache
@require_http_methods(["GET"])
def new_password_sent(request):
    return render(request, "provisioning/reset_sent.html")
