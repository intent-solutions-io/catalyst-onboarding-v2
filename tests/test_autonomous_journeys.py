"""The applicant journeys that need no staff member, over the public forms, the worker and the scripted providers
(bead bbl.24.9), and the two places where the reply journey must stop. Synthetic only."""

import re
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from django.core import mail
from django.db.models import Q
from django.test import Client, override_settings

from agreements.models import CountersignClaim, ProviderObservation, StoredDocument
from applications.models import Application
from assessments import pack, routine
from assessments.models import AssessmentRun
from config import parity
from correspondence import processing, proofs
from correspondence.models import (
    ApprovedMessage,
    QuestionReplyLink,
    ReplyInterpretation,
    StaffItem,
)
from provisioning.models import CredentialSetup, ProvisioningRequest
from tests.test_assessment import scripted
from tests.test_clarification import ANSWER, answer, interpretation
from tests.test_countersign_release import applicant_signs, cs, reads_now  # noqa: F401
from tests.test_evidence import BASE, FORM
from tests.test_inbound import collect, collecting_mailbox, reply
from tests.test_intake_notice import real_version
from tests.test_invitation import ensure_notice_templates
from tests.test_production_admission import activate
from tests.test_reveal import (  # noqa: F401  (fixtures and helpers)
    LINK_URL,
    a,
    assert_uniform_refusal,
    c,
    d,
    ev,
    g,
    h,
    k,
    link,
    link_template,
    mx,
    otp,
    p2,
    reveal_post,
    run_worker,
    tls,
)
from tests.test_routine_advance import DRAFT, PASS, ask
from tests.test_verification_wording import approve_real
from workflow import admission
from workflow.models import PendingAction

PARSER = "I implemented the parser"
TEAM = "The team built the parser"
PRACTICE = "want to practice testing streaming parsers"
POLICY_SETTINGS = (
    "CATALYST_ENV",
    "CATALYST_PARITY_ACTIVE",
    "CATALYST_ASSESSMENT_LIVE_ACTIVATION",
    "CATALYST_ROUTINE_ADVANCE_ACTIVATION",
    "CATALYST_ASSESSMENT_MODEL",
    "CATALYST_SELECTION_POLICY",
    "CATALYST_SELECTION_POLICY_PACKS",
    "CATALYST_ASSESSMENT_PROMPT_PACK",
    "CATALYST_AGREEMENT_PROVIDER_URL",
)


@pytest.fixture
def pv(link):
    """The countersignature fixtures run on the estate that also sends the credential link."""
    return link


def reading(parser_quote, *, answered=False, clarify=False):
    """One scripted assessment: admit, or hold with a question about the applicant's own part."""
    ids = [x["id"] for x in pack.load().criteria]
    out = dict(
        schema_version="3",
        criteria=[
            dict(
                criterion_id=i,
                rating="partly_supported",
                summary="A specific applicant statement.",
                citations=[
                    dict(
                        evidence_alias="C1",
                        quote=PRACTICE if i == "purpose_fit" else parser_quote,
                    )
                ],
            )
            for i in ids
        ],
        recommendation="admit",
        recommendation_basis="All required statements are specific.",
        basis_criteria=ids,
        confidence="high",
        proposed_questions=[],
        injection_suspected=False,
        injection_citations=[],
        limitations=[],
    )
    if answered:
        out["criteria"][1]["citations"] = [dict(evidence_alias="A1", quote=ANSWER)]
    if clarify:
        out.update(
            recommendation="hold", proposed_questions=ask()["proposed_questions"]
        )
        out["criteria"][1].update(rating="insufficient_evidence", citations=[])
    return out


@pytest.fixture
def drive(link, tls, cs, privileged_reset, monkeypatch, settings):
    """Automatic release and open intake. Returns the driver: submit and verify, then run the assessment."""

    def start(*, prompt_pack="assessment_v6", level=2, clarify=False):
        link_template(link)
        settings.CATALYST_RELEASE_MODE = "automatic"
        settings.CATALYST_REPLY_INTERPRETATION_ACTIVATION = level
        settings.CATALYST_AGENT_CORRESPONDENCE_ACTIVATION = 2
        settings.CATALYST_ROUTINE_DAILY_SENDS = 5
        settings.CATALYST_INTAKE_MODE = "open"
        ensure_notice_templates()
        approve_real(privileged_reset)
        real_version(
            privileged_reset,
            "data_notice",
            2,
            "MiniMax helps review your submitted information.",
        )
        activate(settings)
        settings.CATALYST_ASSESSMENT_PROMPT_PACK = prompt_pack
        settings.CATALYST_SELECTION_POLICY_PACKS = {"SP-PRACTICE-1": prompt_pack}
        # Admission reads the production settings; every provider stays a test double.
        policy = SimpleNamespace(**{n: getattr(settings, n) for n in POLICY_SETTINGS})
        assert parity.automated_admission_enabled(policy)
        monkeypatch.setattr(admission, "settings", policy)
        settings.CATALYST_ENV = "test"
        settings.CATALYST_ASSESSMENT_MODEL = "test"
        settings.CATALYST_ASSESSMENT_LIVE_ACTIVATION = 0

        outputs = [reading(PARSER)]
        if clarify:
            outputs = [
                reading(TEAM, clarify=True),
                DRAFT,
                PASS,
                interpretation(answer()),
                reading(TEAM, answered=True),
            ]
        model = scripted(monkeypatch, *outputs)

        def public_post(path, data):
            with override_settings(
                CATALYST_ENV="production",
                CATALYST_ASSESSMENT_MODEL=policy.CATALYST_ASSESSMENT_MODEL,
                CATALYST_ASSESSMENT_LIVE_ACTIVATION=1,
            ):
                return Client().post(
                    path,
                    urlencode(data),
                    content_type="application/x-www-form-urlencoded",
                )

        first = TEAM if clarify else PARSER
        text = f"{first}. I {PRACTICE}."
        data = dict(BASE, reason=text, contribution=text)
        assert public_post(FORM, data).status_code == 302
        run_worker()
        path = re.search(
            r"http://catalyst.example.test(/confirm/\S+/)", mail.outbox[-1].body
        ).group(1)
        version = re.search(
            r'name="version" value="([^"]+)"', Client().get(path).content.decode()
        ).group(1)
        assert public_post(path, {"version": version}).status_code == 200
        app = Application.objects.get()
        run_worker()
        app.refresh_from_db()
        assert app.contact_verified_at
        assert app.assessment_runs.get().status == "succeeded"
        return app, model

    return start


def answered(env, app, monkeypatch):
    """The applicant answers the mailed question. Returns the confirmation paths mailed back to them."""
    assert app.stage == "awaiting_answers"
    question = ApprovedMessage.objects.get(kind="question")
    env.imap.deliver(reply(question, body=ANSWER + "."))
    wires, real = [], proofs.wire_body

    def record(*args):
        wires.append(real(*args))
        return wires[-1]

    monkeypatch.setattr(proofs, "wire_body", record)
    collect()
    # Until the applicant confirms, the model's reading is advice and decides nothing.
    assert ReplyInterpretation.objects.filter(
        application=app, status="completed"
    ).exists()
    assert_unapplied(app)
    run_worker()
    return [m.group() for w in wires if (m := re.search(r"/confirm/action-\S+?/", w))]


def assert_unapplied(app):
    app.refresh_from_db()
    assert app.stage == "awaiting_answers"
    assert QuestionReplyLink.objects.filter(
        question__application=app,
        state="pending",
        inbound_message__trust_decision="trusted",
    ).exists()
    assert not app.events.filter(kind="question_outcomes_confirmed").exists()
    assert not app.qualification_decisions.exists()


def assert_reaches_activation(env, app, *, settled_by_policy=()):
    """From the routine admission to a redeemed credential link, with no staff member anywhere. The only alerts the
    case ever had are `settled_by_policy`, and the reply policy itself settled them."""
    app.refresh_from_db()
    decision = app.qualification_decisions.get()
    assert (decision.outcome, decision.actor_ref) == ("admit", routine.ACTOR)
    assert app.events.filter(kind="qualification_admit").exists()
    for done, key in enumerate(("nda", "user_agreement"), start=1):
        assert not ProvisioningRequest.objects.filter(application=app).exists()
        instance = applicant_signs(env, app, key)
        reads_now()
        reads_now()
        assert CountersignClaim.objects.get(instance=instance).state == "signed"
        assert ProviderObservation.objects.filter(
            instance=instance,
            identity_match=True,
            recipients_match=True,
            all_required_signed=True,
        ).exists()
        assert StoredDocument.objects.filter(instance=instance).exists()
        assert (
            StoredDocument.objects.filter(application=app)
            .values("instance")
            .distinct()
            .count()
            == done
        )
    request = ProvisioningRequest.objects.get(application=app)
    assert request.approved_by == "auto-release"
    token = LINK_URL.search(mail.outbox[-1].body).group(1)
    assert reveal_post(token).status_code == 200
    run_worker()
    app.refresh_from_db()
    request.refresh_from_db()
    assert (app.stage, request.status) == ("active", "active")
    setup = CredentialSetup.objects.get(
        request__application=app, revealed_at__isnull=False
    )
    assert setup.state == "completed"
    assert_uniform_refusal(reveal_post(token))
    assert not app.events.filter(
        Q(actor_type="staff")
        | Q(actor_ref__startswith="user:")
        | Q(actor_ref__startswith="owner_command")
    ).exists()
    # The collecting fixture starts on a mailbox with older mail, which opens one mailbox-level notice.
    alerts = StaffItem.objects.exclude(reason_code="mailbox_history_out_of_scope")
    assert [(i.reason_code, i.resolution.resolved_by) for i in alerts] == [
        (code, processing.REPLY_POLICY_ACTOR) for code in settled_by_policy
    ]


@pytest.mark.parametrize(
    ("prompt_pack", "level"),
    [
        pytest.param("assessment_v5", 1, id="live_profile"),
        pytest.param("assessment_v6", 2, id="candidate_profile"),
    ],
)
def test_the_ordinary_journey_reaches_activation_without_staff(
    drive, link, prompt_pack, level
):
    """Intake to activation, the one-time link redeemed once, on the live and on the candidate profile."""
    app, _ = drive(prompt_pack=prompt_pack, level=level)
    assert_reaches_activation(link, app)


def test_a_confirmed_clarification_reaches_activation_without_staff(
    drive,
    link,
    tls,
    settings,
    monkeypatch,
):
    """Per-answer pack and reply level 2: the applicant's confirmation applies the reading, then the same end."""
    with collecting_mailbox(link, tls, settings):
        app, _ = drive(clarify=True)
        (path,) = answered(link, app, monkeypatch)
        assert_unapplied(app)
        assert Client().post(path).status_code == 200
        run_worker()
        assert app.events.filter(kind="question_outcomes_confirmed").exists()
        assert app.assessment_runs.filter(status="succeeded").count() == 2
        assert_reaches_activation(link, app, settled_by_policy=["reply_needs_review"])


def test_a_confirmed_answer_the_pack_cannot_reread_waits_for_a_person(
    drive,
    link,
    tls,
    settings,
    monkeypatch,
):
    """assessment_v5 refuses the rerun before any model request, and the case is left for a person."""
    with collecting_mailbox(link, tls, settings):
        app, model = drive(prompt_pack="assessment_v5", clarify=True)
        (path,) = answered(link, app, monkeypatch)
        asked = model["calls"]
        assert Client().post(path).status_code == 200
        run_worker()
        run = AssessmentRun.objects.filter(application=app).order_by("-pk").first()
        assert (run.status, run.error_code, run.requests_used) == (
            "refused",
            "answer_provenance_pack_required",
            0,
        )
        assert model["calls"] == asked
        app.refresh_from_db()
        assert app.stage == "assessing"
        assert not app.qualification_decisions.exists()
        assert StaffItem.objects.filter(
            application=app, status="open", reason_code="assessment_input_changed"
        ).exists()


@pytest.mark.parametrize("level", ["level_1", "rolled_back_to_level_1"])
def test_reply_level_1_leaves_the_reading_advisory(
    drive,
    link,
    tls,
    settings,
    monkeypatch,
    level,
):
    """No confirmation is mailed at level 1, and a link mailed at level 2 stops working after the rollback."""
    with collecting_mailbox(link, tls, settings):
        app, _ = drive(clarify=True, level=1 if level == "level_1" else 2)
        paths = answered(link, app, monkeypatch)
        if level == "level_1":
            assert paths == []
        else:
            (path,) = paths
            settings.CATALYST_REPLY_INTERPRETATION_ACTIVATION = 1
            assert Client().post(path).status_code == 410
            run_worker()
            assert PendingAction.objects.filter(
                kind="interpret_reply", status="held"
            ).exists()
        assert_unapplied(app)
        assert StaffItem.objects.filter(
            application=app, status="open", reason_code="reply_needs_review"
        ).exists()
