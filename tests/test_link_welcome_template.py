"""bbl.14.2: the template key of the one-time-link welcome and the mode-aware gate that decides whether an approved
version may carry the link. Synthetic only: every version is invented, the wording is a placeholder (the real wording
is the owner's and is not in this repository), and nothing here sends a message or selects the mode."""

from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps

from correspondence import messages, outbound, proofs
from correspondence.firstgen_wording import V2_ONLY
from correspondence.models import MessageTemplate, MessageTemplateVersion
from correspondence.rendering import TemplateRefused, canonical_digest, check_version
from provisioning import password_welcome
from provisioning.models import CredentialSetup
from tests.support import manage_as_owner
from tests.test_intake_notice import template_owner

SEED = import_module("correspondence.migrations.0032_link_welcome_template")
LINK = CredentialSetup.Mode.ONE_TIME_LINK
PASSWORD = CredentialSetup.Mode.ONE_TIME_PASSWORD
DEFAULT_VARIABLES = ("display_name", "mailbox_address", "link")


def version(variables=DEFAULT_VARIABLES, secret=True, body_text=None):
    """An in-memory stand-in with the fields the gate reads. By default the body places every declared variable."""
    if body_text is None:
        body_text = " ".join(f"${name}" for name in variables)
    return SimpleNamespace(
        variables=list(variables), secret_bearing=secret, body_text=body_text
    )


def link_template():
    template, _ = MessageTemplate.objects.get_or_create(
        key=password_welcome.LINK_TEMPLATE,
        defaults={"purpose": "synthetic", "secret_bearing": True},
    )
    return template


def stored_version(template, number, variables=DEFAULT_VARIABLES):
    body = "Hello $display_name,\n\n" + "".join(
        f"{name}: ${name}\n" for name in variables if name != "display_name"
    )
    return MessageTemplateVersion.objects.create(
        template=template,
        version=number,
        subject="Your mailbox",
        body_text=body,
        variables=list(variables),
        secret_bearing=True,
        content_sha256=canonical_digest("Your mailbox", body),
    )


# --- the key ------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_bbl142_the_seed_is_idempotent_and_the_key_is_secret_bearing_with_no_version():
    link_template()  # the seeded row, or the same row created here when an earlier reset removed it
    SEED.seed_template(apps, None)
    SEED.seed_template(apps, None)
    template = MessageTemplate.objects.get(key=SEED.KEY)
    assert SEED.KEY == password_welcome.LINK_TEMPLATE == "provisioning_welcome_link"
    assert template.secret_bearing is True
    assert template.versions.count() == 0


def test_bbl142_the_migration_seeds_the_key_reverses_it_when_empty_and_keeps_it_once_it_has_a_version(
    privileged_reset,
):
    owner = privileged_reset.connect("owner", autocommit=True)

    def row():
        return owner.execute(
            "SELECT secret_bearing, purpose FROM correspondence_messagetemplate WHERE key = %s",
            [SEED.KEY],
        ).fetchone()

    def versions():
        return owner.execute(
            "SELECT count(*) FROM correspondence_messagetemplateversion v"
            " JOIN correspondence_messagetemplate t ON t.id = v.template_id WHERE t.key = %s",
            [SEED.KEY],
        ).fetchone()[0]

    try:
        manage_as_owner("migrate", "correspondence", "0031", "--verbosity", "0")
        assert row() is None  # an empty key goes away with the migration
        manage_as_owner("migrate", "correspondence", "--verbosity", "0")
        secret_bearing, purpose = row()
        assert secret_bearing is True and "link" in purpose and versions() == 0
        stored_version(link_template(), 1)
        manage_as_owner("migrate", "correspondence", "0031", "--verbosity", "0")
        assert (
            row() is not None and versions() == 1
        )  # a key that has a version is never deleted
    finally:
        manage_as_owner("migrate", "--verbosity", "0")
    assert row() is not None


def test_bbl142_the_key_is_distinct_from_the_password_welcome_and_each_mode_has_its_own():
    assert (
        password_welcome.welcome_template_key(PASSWORD)
        == "provisioning_welcome_password"
    )
    assert password_welcome.welcome_template_key(LINK) == "provisioning_welcome_link"
    assert password_welcome.welcome_template_key(
        PASSWORD
    ) != password_welcome.welcome_template_key(LINK)
    assert (
        password_welcome.welcome_template_key("one_time_password")
        == password_welcome.TEMPLATE
    )
    with pytest.raises(KeyError):
        password_welcome.welcome_template_key(CredentialSetup.Mode.SET_YOUR_OWN)
    assert set(password_welcome.TEMPLATE_FOR_MODE) == {PASSWORD, LINK}


def test_bbl142_the_first_generation_wording_loader_reports_the_key_as_v2_only():
    assert V2_ONLY["provisioning_welcome_link"]


# --- the gate -----------------------------------------------------------------------------------------------------


def test_bbl142_a_link_version_that_declares_the_link_and_not_the_password_passes():
    assert password_welcome.template_problem(version(), LINK) == ""
    full = ("display_name", "first_name", "mailbox_address", "mailbox_username", "link")
    assert password_welcome.template_problem(version(full), LINK) == ""
    assert password_welcome.LINK_WELCOME_VARIABLES == set(full)
    assert password_welcome.LINK_WELCOME_VARIABLES == (
        password_welcome.VARIABLES - {"password"}
    ) | {"link"}


@pytest.mark.parametrize(
    ("candidate", "code"),
    [
        (None, "no_approved_link_welcome_template"),
        (version(("display_name", "mailbox_address")), "welcome_template_lacks_link"),
        (version(("link", "password")), "welcome_template_declares_password"),
        (
            version(("display_name", "link", "surprise")),
            "welcome_template_variable_unknown",
        ),
        (version(secret=False), "welcome_template_not_secret_bearing"),
    ],
)
def test_bbl142_a_link_version_that_cannot_carry_the_link_safely_is_refused_with_its_code(
    candidate, code
):
    assert password_welcome.template_problem(candidate, LINK) == code


def test_bbl142_a_link_welcome_may_never_carry_the_password_even_when_it_also_declares_the_link():
    assert (
        password_welcome.template_problem(
            version(("link", "password", "display_name")), LINK
        )
        == "welcome_template_declares_password"
    )


def test_bbl142_a_link_version_that_declares_the_link_but_never_places_it_is_refused():
    assert (
        password_welcome.template_problem(
            version(
                DEFAULT_VARIABLES, body_text="Hello $display_name, see $mailbox_address"
            ),
            LINK,
        )
        == "welcome_template_link_unused"
    )


@pytest.mark.parametrize(
    ("part", "code"),
    [
        ("body_text", "placeholder_outside_allow_list"),
        ("body_html", "placeholder_outside_allow_list"),
        ("subject", "placeholder_in_subject"),
    ],
)
def test_bbl142_a_link_version_with_an_undeclared_password_anywhere_is_refused_at_approval(
    part, code
):
    fields = {
        "variables": ["display_name", "link"],
        "body_text": "Hello $display_name, open $link",
        "body_html": "",
        "subject": "Welcome",
        "secret_bearing": True,
        "template": SimpleNamespace(secret_bearing=True),
    }
    fields[part] = (
        '<p><a href="$link">open</a> $password</p>'
        if part == "body_html"
        else fields[part] + " $password"
    )
    with pytest.raises(TemplateRefused) as refused:
        check_version(SimpleNamespace(**fields))
    assert str(refused.value) == code


def test_bbl142_the_password_gate_is_unchanged_for_the_default_and_the_explicit_mode():
    good = version(("display_name", "mailbox_address", "password"))
    for call in (
        lambda v: password_welcome.template_problem(v),
        lambda v: password_welcome.template_problem(v, PASSWORD),
    ):
        assert call(good) == ""
        assert call(None) == "no_approved_password_welcome_template"
        assert call(version(("display_name",))) == "welcome_template_lacks_password"
        assert (
            call(version(("password", "surprise")))
            == "welcome_template_variable_unknown"
        )
        assert (
            call(version(("password",), secret=False))
            == "welcome_template_not_secret_bearing"
        )
        # a link version is not a password version: it lacks `$password`
        assert call(version(DEFAULT_VARIABLES)) == "welcome_template_lacks_password"


def test_bbl142_a_password_version_is_not_a_link_version():
    assert (
        password_welcome.template_problem(version(("display_name", "password")), LINK)
        == "welcome_template_lacks_link"
    )


# --- approval and the secret-bearing handling ---------------------------------------------------------------------


def test_bbl142_only_an_approved_link_version_is_current_and_the_password_key_is_untouched(
    privileged_reset,
):
    template = link_template()
    password_template, _ = MessageTemplate.objects.get_or_create(
        key=password_welcome.TEMPLATE,
        defaults={"purpose": "synthetic", "secret_bearing": True},
    )
    draft = stored_version(template, 1)
    assert outbound.current_template_version(password_welcome.LINK_TEMPLATE) is None
    approved = outbound.approve_template_version(
        draft.pk, template_owner(privileged_reset, "link-owner")
    )
    newer_draft = stored_version(template, 2)
    current = outbound.current_template_version(password_welcome.LINK_TEMPLATE)
    assert current.pk == approved.pk and current.pk != newer_draft.pk
    assert password_welcome.template_problem(current, LINK) == ""
    assert outbound.current_template_version(password_welcome.TEMPLATE) is None
    assert password_template.versions.count() == 0


def test_bbl142_a_link_welcome_is_never_frozen_and_never_filed_to_sent(
    privileged_reset, monkeypatch, settings
):
    template = link_template()
    stored = outbound.approve_template_version(
        stored_version(template, 1).pk,
        template_owner(privileged_reset, "link-freeze-owner"),
    )
    with pytest.raises(outbound.Refused, match="secret_bearing_kind_not_in_this_task"):
        outbound._freeze(
            None,
            "synthetic",
            "applicant@example.test",
            stored,
            {
                "display_name": "Ada",
                "mailbox_address": "ada@mail.example.test",
                "link": "https://example.test/x",
            },
            None,
            None,
        )
    settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    monkeypatch.setattr(proofs, "request_for", lambda message: None)
    message = SimpleNamespace(template_version=stored)
    assert messages.secret_bearing(message) is True
    messages.enqueue_file_copy(
        message, 0
    )  # returns before touching a row: nothing is filed
