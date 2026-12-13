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

Both pages are limited per client and per token (9kg.29, config.throttle): a burst gets the one 429 page before any
lookup, so an unknown token is refused exactly like a known one; a POST with the store down is refused with the 503
page, a GET is still served.
"""

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from config import throttle
from config.client_identity import client_identity

from . import credentials


def _closed(request, status=404):
    return render(request, "provisioning/setup_closed.html", status=status)


def _limited(request, token, scope):
    """The throttle for a link page: client and token buckets; writes fail closed, reads open."""
    throttle.enforce(
        request,
        (
            f"{scope}-client",
            client_identity(request),
            settings.CATALYST_THROTTLE_LINK_PER_CLIENT,
        ),
        (f"{scope}-token", token, settings.CATALYST_THROTTLE_LINK_PER_TOKEN),
        issuance=request.method == "POST",
    )


REVEAL_ACTION = "reveal"  # the reveal form's one button; the set-your-own form has none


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
        _limited(request, token, "setup")
    except throttle.Refused as refused:
        return refused.response
    if request.method == "GET":
        found = credentials.live_setup(token)
        if found is not None:
            credentials.mark_presented(found)
            return render(request, "provisioning/setup.html", {"error": ""})
        found = credentials.live_setup(token, link=True)
        if found is None:
            return _closed(request)
        credentials.mark_presented(
            found
        )  # the page decrypts and consumes nothing: a prefetch is harmless
        return render(request, "provisioning/reveal.html")
    if request.POST.get("action") == REVEAL_ACTION:
        return _reveal(request, token)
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
