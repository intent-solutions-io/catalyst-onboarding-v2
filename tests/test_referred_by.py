"""bgl.26: the optional "Referred by" answer on the request form.

It is stored in the submission only when given, shown back to the applicant before confirmation and to staff in the
dossier, refused past its length limit, and never carried into the model assessment. Synthetic data only.
"""

import json

import pytest

from applications.admin import describe_answers
from applications.forms import REFERRED_BY_MAX
from applications.models import Application, SubmissionVersion
from assessments import pack, snapshot
from tests import support
from tests.test_assessment import a, queued  # noqa: F401
from tests.test_confirmation import intake, link_for, path_of
from tests.test_evidence import ev  # noqa: F401
from tests.test_inbound import tls  # noqa: F401
from tests.test_intake import VALID, counts, post
from tests.test_outbound import p2  # noqa: F401

REFERRER = "Hedy Example"


@pytest.mark.django_db
def test_bgl26_a_given_referral_is_stored_tidied_and_shown_to_the_applicant_and_staff(
    client,
):
    app = intake(referred_by=f"  {REFERRER}\n  via the   meetup ")
    fields = SubmissionVersion.objects.get(application=app).submitted_fields
    assert fields["referred_by"] == f"{REFERRER} via the meetup"
    page = client.get(path_of(link_for(app))).content.decode()
    assert "<dt>Referred by</dt><dd>Hedy Example via the meetup</dd>" in page
    assert ("Referred by", f"{REFERRER} via the meetup") in _rows(fields)


@pytest.mark.django_db
def test_bgl26_a_blank_referral_leaves_the_stored_shape_unchanged(client):
    app = intake(referred_by="   ")
    fields = SubmissionVersion.objects.get(application=app).submitted_fields
    assert fields == {
        "name": VALID["name"],
        "email": VALID["email"],
        "reason": VALID["reason"],
        **support.STORED_ANSWERS,
    }
    assert "Referred by" not in client.get(path_of(link_for(app))).content.decode()
    assert ("Referred by", "not given") in _rows(fields)


@pytest.mark.django_db
def test_bgl26_a_referral_past_its_limit_is_a_form_error_and_records_nothing(client):
    before = counts()
    response = post(client, referred_by="x" * (REFERRED_BY_MAX + 1))
    assert response.status_code == 200
    assert "Referred by: Ensure this value has at most" in response.content.decode()
    assert counts() == before and not Application.objects.exists()


@pytest.mark.django_db
def test_bgl26_the_form_offers_the_optional_referral_field(client):
    body = post(client, name="").content.decode()  # an invalid post re-renders the form
    assert (
        'name="referred_by"' in body
        and 'Referred by <span class="field-hint">(optional)</span>' in body
    )


def test_bgl26_the_referral_never_reaches_the_model_assessment(
    a, monkeypatch, settings
):  # noqa: F811
    app, run, _ = queued(a, monkeypatch, settings, referred_by=REFERRER)
    adopted = app.adoptions.get().submission_version
    assert (
        adopted.submitted_fields["referred_by"] == REFERRER
    )  # the fixture did carry it
    selected = pack.load(run.prompt_pack)
    frozen = snapshot.manifest(app, selected)
    request = snapshot.build_request(app, frozen, selected)
    carried = json.dumps(
        [frozen, request.system, request.prompt, request.items, sorted(request.fields)],
        default=str,
    )
    assert REFERRER not in carried and "referred_by" not in carried


def _rows(fields):
    html = str(describe_answers(fields))
    return [
        ("Referred by", value)
        for value in ("not given", f"{REFERRER} via the meetup")
        if f"<dt>Referred by</dt><dd>{value}</dd>" in html
    ]
