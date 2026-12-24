"""bbl.14.7: `manage.py catalyst_load_private_template` publishes wording kept in private files as a draft version of
`provisioning_welcome_link`. Every file here is invented placeholder text written to a temporary directory outside the
repository: the owner's real wording is never in this repository, and the command never prints any wording."""

import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from agreements import signed_copy
from correspondence import outbound
from correspondence.models import MessageTemplate, MessageTemplateVersion
from correspondence.rendering import render, render_html, version_digest
from correspondence.management.commands import catalyst_load_private_template as loader
from provisioning import password_welcome
from provisioning.models import CredentialSetup
from tests.test_intake_notice import template_owner

KEY = password_welcome.LINK_TEMPLATE
SUBJECT = "Synthetic subject line"
TEXT = "Hello {{FIRST_NAME}},\n\nSynthetic mailbox {{MAILBOX_ADDRESS}} costs $5.\nOpen this once: {{PASSWORD_LINK}}\n"
HTML = (
    "<!-- authoring note naming {{FIRST_NAME}} and {{PASSWORD_LINK}} and $link -->\n"
    "<!--[if mso]><p>synthetic outlook note</p><![endif]-->\n"
    "<p>Hello {{FIRST_NAME}}, mailbox {{MAILBOX_ADDRESS}} costs $5.</p>\n"
    '<p><a href="{{PASSWORD_LINK}}">Synthetic open button</a></p>\n'
)
BINDS = (
    "--bind",
    "FIRST_NAME=first_name",
    "--bind",
    "MAILBOX_ADDRESS=mailbox_address",
    "--bind",
    "PASSWORD_LINK=link",
)
WORDS = (
    "Synthetic",
    "Hello",
    "button",
    "authoring",
    "costs",
    "Open this once",
)  # the wording: none of it may be printed
LINK = "https://catalyst.example.test/welcome/abc123/"


def link_template():
    template, _ = MessageTemplate.objects.get_or_create(
        key=KEY, defaults={"purpose": "synthetic", "secret_bearing": True}
    )
    return template


@pytest.fixture
def private(tmp_path):
    """Private files outside the repository; `files(text=..., html=..., subject=...)` rewrites them."""

    def write(name, content):
        path = tmp_path / name
        path.write_text(content)
        return str(path)

    def files(text=TEXT, html=HTML, subject=SUBJECT):
        args = [
            "--subject-file",
            write("subject.txt", subject + "\n"),
            "--text-file",
            write("welcome.txt", text),
        ]
        if html is not None:
            args += ["--html-file", write("welcome.html", html)]
        return args

    return files


def run(*args, key=KEY):
    out, err = StringIO(), StringIO()
    try:
        call_command(
            "catalyst_load_private_template",
            "--key",
            key,
            *args,
            stdout=out,
            stderr=err,
        )
    finally:
        printed = out.getvalue() + err.getvalue()
        assert not any(
            word in printed for word in WORDS
        )  # nothing the command prints is the wording
    return json.loads(out.getvalue()), out.getvalue()


def versions():
    return MessageTemplateVersion.objects.filter(template__key=KEY)


@pytest.mark.django_db
def test_bbl147_a_dry_run_writes_nothing_and_reports_the_would_be_version(private):
    link_template()
    report, _ = run(*private(), *BINDS)
    assert versions().count() == 0
    page = (
        "<!--[if mso]><p>synthetic outlook note</p><![endif]-->\n"
        "<p>Hello $first_name, mailbox $mailbox_address costs $$5.</p>\n"
        '<p><a href="$link">Synthetic open button</a></p>\n'
    )
    digest = version_digest(
        SUBJECT,
        "Hello $first_name,\n\nSynthetic mailbox $mailbox_address costs $$5.\nOpen this once: $link\n",
        page,
    )
    # the authoring comment is gone, the conditional one stays, and the report is only facts about the content
    assert report["sha256"] == digest
    assert (
        report["key"],
        report["version"],
        report["dry_run"],
        report["added"],
        report["would_add"],
    ) == (KEY, 1, True, False, True)
    assert (
        report["variables"] == ["first_name", "link", "mailbox_address"]
        and report["secret_bearing"] is True
    )
    assert report["html_comments_removed"] == 1 and "approval_ref" not in report
    explicit, _ = run(*private(), *BINDS, "--dry-run")
    assert explicit == report and versions().count() == 0


@pytest.mark.django_db
def test_bbl147_apply_adds_one_unapproved_draft_with_the_converted_wording_and_a_second_apply_is_a_no_op(
    private,
):
    link_template()
    args = (*private(), *BINDS, "--apply", "--approval-ref", "bbl.14.7")
    first, _ = run(*args)
    [version] = versions()
    assert (
        first["added"],
        first["version"],
        first["status"],
        first["approval_ref"],
    ) == (True, 1, "draft", "bbl.14.7")
    assert (
        version.status,
        version.synthetic,
        version.secret_bearing,
        version.approved_by,
    ) == ("draft", False, True, "")
    assert version.approved_at is None and version.subject == SUBJECT
    assert version.variables == ["first_name", "link", "mailbox_address"]
    assert (
        version.body_text
        == "Hello $first_name,\n\nSynthetic mailbox $mailbox_address costs $$5.\nOpen this once: $link\n"
    )
    assert (
        '<a href="$link">Synthetic open button</a>' in version.body_html
        and "authoring" not in version.body_html
    )
    assert "[if mso]" in version.body_html and version.content_sha256 == first["sha256"]
    assert (
        password_welcome.template_problem(version, CredentialSetup.Mode.ONE_TIME_LINK)
        == ""
    )
    second, _ = run(*args)
    assert (second["added"], second["version"], second["sha256"]) == (
        False,
        1,
        first["sha256"],
    )
    assert versions().count() == 1
    changed, _ = run(
        *private(subject="Another synthetic subject"),
        *BINDS,
        "--apply",
        "--approval-ref",
        "bbl.14.7",
    )
    assert (changed["added"], changed["version"]) == (
        True,
        2,
    ) and versions().count() == 2  # new content, next version


@pytest.mark.django_db
def test_bbl147_a_text_only_version_is_loaded_when_no_html_file_is_given(private):
    link_template()
    report, _ = run(
        *private(html=None), *BINDS, "--apply", "--approval-ref", "bbl.14.7"
    )
    version = versions().get()
    assert (report["html_length"], version.body_html) == (
        0,
        "",
    ) and version.content_sha256 == version_digest(SUBJECT, version.body_text)


def test_bbl147_approval_stays_with_the_staff_service_and_the_approved_html_carries_the_link(
    privileged_reset, private
):
    link_template()
    run(*private(), *BINDS, "--apply", "--approval-ref", "bbl.14.7")
    version = versions().get()
    owner = template_owner(privileged_reset, "private-loader-owner")
    approved = outbound.approve_template_version(
        version.pk, owner, expected_digest=version.content_sha256
    )
    assert (
        approved.status == "approved"
        and outbound.current_template_version(KEY).pk == version.pk
    )
    values = {"first_name": "Sam", "mailbox_address": "sam@example.test", "link": LINK}
    assert f'<a href="{LINK}">Synthetic open button</a>' in render_html(
        approved, values
    )
    assert (
        f"Open this once: {LINK}" in render(approved, values)[1]
        and "costs $5." in render(approved, values)[1]
    )


@pytest.mark.django_db
def test_bbl147_the_key_is_limited_to_the_allow_list_and_a_missing_template_is_refused(
    private, monkeypatch
):
    with pytest.raises(CommandError, match="invalid choice"):
        call_command(
            "catalyst_load_private_template",
            "--key",
            "provisioning_welcome_password",
            *private(),
            *BINDS,
        )
    monkeypatch.setitem(
        loader.KEYS, "synthetic_template_without_a_row", loader.KEYS[KEY]
    )
    with pytest.raises(CommandError, match="missing"):
        call_command(
            "catalyst_load_private_template",
            "--key",
            "synthetic_template_without_a_row",
            *private(),
            *BINDS,
        )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("kind", "binds", "text", "html", "code"),
    [
        ("unbound token", BINDS[:4], TEXT, HTML, "token_unbound:PASSWORD_LINK"),
        (
            "a password token",
            BINDS,
            TEXT + "{{PASSWORD}}\n",
            HTML,
            "token_unbound:PASSWORD",
        ),
        (
            "a password variable",
            (*BINDS, "--bind", "TEMP_PASSWORD=password"),
            TEXT,
            HTML,
            "password_variable_refused",
        ),
        (
            "a variable outside the link allow-list",
            (*BINDS, "--bind", "OTHER=token"),
            TEXT,
            HTML,
            "variable_outside_allow_list",
        ),
        (
            "no link anywhere",
            BINDS,
            "Hello {{FIRST_NAME}}\n",
            "<p>{{FIRST_NAME}}</p>\n",
            "required_variable_missing:link",
        ),
        (
            "a link placed only in the HTML",
            BINDS,
            "Hello {{FIRST_NAME}}\n",
            HTML,
            "welcome_template_link_unused",
        ),
        (
            "no link in the HTML",
            BINDS,
            TEXT,
            "<p>Hello {{FIRST_NAME}}</p>\n",
            "html_lacks_required_variable",
        ),
        (
            "the link outside an href",
            BINDS,
            TEXT,
            '<p>{{PASSWORD_LINK}}</p><a href="{{PASSWORD_LINK}}">x</a>\n',
            "html_link_outside_href",
        ),
        (
            "a token in a tag attribute",
            BINDS,
            TEXT,
            '<a href="{{PASSWORD_LINK}}" title="{{FIRST_NAME}}">x</a>\n',
            "html_placeholder_inside_tag",
        ),
        (
            "a template construct left over",
            BINDS,
            TEXT + "{{ lower }}\n",
            HTML,
            "unrecognized_template_construct",
        ),
        ("a script", BINDS, TEXT, HTML + "<script>1</script>\n", "html_script_refused"),
    ],
)
def test_bbl147_every_unsafe_input_is_refused_and_nothing_is_written(
    private, kind, binds, text, html, code
):
    link_template()
    with pytest.raises(
        CommandError, match=f"refused, nothing written: {code}"
    ) as refused:
        run(
            *private(text=text, html=html),
            *binds,
            "--apply",
            "--approval-ref",
            "bbl.14.7",
        )
    assert versions().count() == 0, kind
    assert not any(
        word in str(refused.value) for word in WORDS
    )  # a refusal names a code, never the wording


@pytest.mark.django_db
def test_bbl26_the_wording_of_a_signed_copy_must_place_the_link_in_both_parts(private):
    key = "signed_copy_nda"
    MessageTemplate.objects.get_or_create(
        key=key, defaults={"purpose": "synthetic", "secret_bearing": True}
    )
    before = MessageTemplateVersion.objects.filter(template__key=key).count()
    text = "Hello {{FIRST_NAME}},\n\nSynthetic copy: {{DOWNLOAD_LINK}}\n"
    page = '<p>Hello {{FIRST_NAME}}: <a href="{{DOWNLOAD_LINK}}">Synthetic</a></p>\n'
    binds = ("--bind", "FIRST_NAME=first_name", "--bind", "DOWNLOAD_LINK=link")
    apply = (*binds, "--apply", "--approval-ref", "bbl.26")
    for part, wrong in (
        ("text", {"text": "Hello {{FIRST_NAME}}\n", "html": page}),
        ("html", {"text": text, "html": "<p>{{FIRST_NAME}}</p>\n"}),
    ):
        with pytest.raises(CommandError, match=f"{part}_lacks_required_variable"):
            run(*private(**wrong), *apply, key=key)
    with pytest.raises(CommandError, match="variable_outside_allow_list"):
        run(
            *private(text=text + "{{BOX}}\n", html=page),
            *(*apply, "--bind", "BOX=mailbox_address"),
            key=key,
        )
    report, _ = run(*private(text=text, html=page), *apply, key=key)
    assert (report["version"], report["status"]) == (before + 1, "draft")
    mail = signed_copy.wording("nda", "Ada Example", LINK)
    assert (mail.version, mail.subject) == (before + 1, SUBJECT)
    assert f"Synthetic copy: {LINK}" in mail.text  # a draft is shown as text only
    version = MessageTemplateVersion.objects.get(template__key=key, version=before + 1)
    assert 'href="$link"' in version.body_html and version.secret_bearing


@pytest.mark.django_db
def test_bbl147_malformed_bindings_subjects_and_paths_are_refused(private, tmp_path):
    link_template()
    ref = ("--apply", "--approval-ref", "bbl.14.7")
    for binds, code in (
        (("--bind", "first_name=first_name"), "bind_malformed"),
        ((*BINDS, "--bind", "FIRST_NAME=display_name"), "bind_duplicate_token"),
        ((), "bind_missing"),
    ):
        with pytest.raises(CommandError, match=code):
            run(*private(), *binds, *ref)
    for subject, code in (
        ("Hello $link", "placeholder_in_subject"),
        ("{{FIRST_NAME}}", "placeholder_in_subject"),
        ("two\nlines", "subject_must_be_one_line"),
        ("   ", "subject_must_be_one_line"),
    ):
        with pytest.raises(CommandError, match=code):
            run(*private(subject=subject), *BINDS, *ref)
    args = private()
    subject_file, text_file = args[1], args[3]
    with pytest.raises(CommandError, match="exactly_one_of_subject"):
        run("--text-file", text_file, *BINDS, *ref)
    with pytest.raises(CommandError, match="exactly_one_of_subject"):
        run(
            "--subject",
            SUBJECT,
            "--subject-file",
            subject_file,
            "--text-file",
            text_file,
            *BINDS,
            *ref,
        )
    inside = Path(
        __file__
    ).resolve()  # a file inside this repository: the wording may never live here
    with pytest.raises(CommandError, match="text_path_inside_repository"):
        run("--subject", SUBJECT, "--text-file", str(inside), *BINDS, *ref)
    with pytest.raises(CommandError, match="text_file_missing"):
        run(
            "--subject",
            SUBJECT,
            "--text-file",
            str(tmp_path / "absent.txt"),
            *BINDS,
            *ref,
        )
    (tmp_path / "binary.txt").write_bytes(b"\xff\xfe")
    with pytest.raises(CommandError, match="text_file_not_utf8"):
        run(
            "--subject",
            SUBJECT,
            "--text-file",
            str(tmp_path / "binary.txt"),
            *BINDS,
            *ref,
        )
    assert versions().count() == 0
    inline, _ = run(
        "--subject", SUBJECT, "--text-file", text_file, *BINDS
    )  # an inline subject is allowed
    assert inline["would_add"] is True


@pytest.mark.django_db
def test_bbl147_writing_needs_apply_with_a_decision_code(private):
    link_template()
    with pytest.raises(CommandError, match="--approval-ref is required"):
        run(*private(), *BINDS, "--apply")
    with pytest.raises(CommandError, match="decision code"):
        run(*private(), *BINDS, "--apply", "--approval-ref", "Free text")
    with pytest.raises(CommandError, match="needs --apply"):
        run(*private(), *BINDS, "--approval-ref", "bbl.14.7")
    with pytest.raises(CommandError, match="exclude each other"):
        run(*private(), *BINDS, "--apply", "--dry-run", "--approval-ref", "bbl.14.7")
    assert versions().count() == 0
