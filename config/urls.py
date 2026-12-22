# Public intake (S1-T4), contact confirmation (S1-T6), the read-only staff view (S1-T7) and the permissioned
# correspondence, assessment, agreement and provisioning staff screens (P2 to P5), listed first so the admin's catch-all never shadows them.
from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from accounts.browser_access import access
from agreements.views import signing_return
from correspondence.proofs import confirm as confirm_mail_action
from config import health
from config.staff_admin import configure_site
from workflow.staff_admission import approved_admission

configure_site()

urlpatterns = [
    path("staff/account/", access, name="staff_access"),
    path("staff/account/change/", access, {"change": True}, name="staff_change"),
    path(
        "confirm/action-<str:token>/", confirm_mail_action, name="confirm_mail_action"
    ),
    path(
        "healthz", health.healthz, name="healthz"
    ),  # 6B.3: through the proxy's local socket only (HostGuard)
    path("readyz", health.readyz, name="readyz"),
    path(
        "staff/p2/replies/<uuid:public_id>/approved-admission/",
        approved_admission,
        name="approved_admission",
    ),
    path("staff/p2/", include("correspondence.staff_urls")),
    path("staff/p3/", include("assessments.staff_urls")),
    path("staff/p4/", include("agreements.staff_urls")),
    path("staff/p5/", include("provisioning.staff_urls")),
    path("staff/legacy/", include("firstgen.staff_urls")),
    path("staff/", admin.site.urls),
    path(
        "setup/", include("provisioning.urls")
    ),  # applications.links.SETUP_PATH (P5 5B.2)
    path(
        "withdraw/", include("provisioning.withdraw_urls")
    ),  # applications.links.WITHDRAW_PATH (P5 5B.3)
    path(
        "signing/return/", signing_return, name="signing_return"
    ),  # agreements.provider.RETURN_PATH (bgl.8, 034 row 29)
    # The first generation's exact path, which its envelopes in flight redirect to: a route, not an APPEND_SLASH hop.
    path("signing/return", signing_return, name="signing_return_exact"),
    path("", include("applications.urls")),
]
# The Documenso webhook (P4 4B.2, 021 section 6): mounted only in test and development until the P6 exposure
# decision (P4-D-17).
if settings.CATALYST_ENV in ("test", "development"):
    from agreements.views import documenso_webhook

    urlpatterns.insert(
        0, path("hooks/documenso/", documenso_webhook, name="documenso_webhook")
    )
