"""Keeps confirmation tokens out of Django's own log records and caches (D-24; TEST-S1-16).

Django's request logger names the path of every 4xx and 5xx response, its CSRF logger names the path of a
refused POST, and the development server logs every request line. A confirmation link carries its signed
token in the path, so this filter rewrites any such record with the token replaced. It is attached to
those loggers themselves (CatalystConfig.ready), so it applies whatever handlers are configured. A
rewritten record also loses its `request` attribute, which a handler or error report could print with the
path (the default admin-mail handler builds one only when ADMINS is set; it is not set).
Stated limit: it covers this process's log records only, never a proxy's or server's access log.

The one-time reveal page (bbl.14.4) is served at `SETUP_PATH + <token> + "/"`, the same path as the set-your-own-password
page, so this filter, the private-response middleware below and the proxy log redaction generated from `PRIVATE_PATHS`
(scripts/render_caddyfile.py) already cover it. The token in that path is the key that opens the sealed mailbox
password (provisioning.reveal), so a log that keeps it, here or in front of this process, is a log that holds the means to
open a live link. tests/test_reveal.py pins all three.

`PrivateConfirmationResponses` is the outermost middleware: every response under the confirmation path,
including those Django builds outside the view (CSRF 403, 405, 404 from the resolver, the trailing-slash
redirect, a 500), is sent with `Cache-Control: no-store` and `Referrer-Policy: same-origin` (the token reaches no other site; `no-referrer`
made browsers post `Origin: null`, which the CSRF check refuses).
"""

import logging
import re

from django.utils.cache import patch_cache_control

from applications.links import CONFIRM_PATH, SETUP_PATH, WITHDRAW_PATH

PRIVATE_PATHS = (CONFIRM_PATH, SETUP_PATH, WITHDRAW_PATH)
TOKEN_IN_PATH = re.compile(
    "(" + "|".join(re.escape(p) for p in PRIVATE_PATHS) + r")[^/\s?#\"']+"
)
LOGGERS = ("django.request", "django.security.csrf", "django.server")


class RedactConfirmationTokens(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        redacted = TOKEN_IN_PATH.sub(lambda m: m.group(1) + "[redacted]", message)
        if redacted != message:
            record.msg, record.args = redacted, ()
            if hasattr(record, "request"):
                record.request = None
        return True


class PrivateConfirmationResponses:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith(PRIVATE_PATHS):
            patch_cache_control(response, no_store=True, private=True)
            response["Referrer-Policy"] = (
                "same-origin"  # a token goes back only to this site; see settings
            )
        return response


def install():
    for name in LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactConfirmationTokens) for f in logger.filters):
            logger.addFilter(RedactConfirmationTokens())
