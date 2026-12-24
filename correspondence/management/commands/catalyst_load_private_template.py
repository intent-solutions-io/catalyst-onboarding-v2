"""Publish an approved wording kept outside this repository as a draft template version (bead bbl.14.7).

    manage.py catalyst_load_private_template --key provisioning_welcome_link \\
        --subject-file <private subject file> --text-file <private text file> --html-file <private HTML file> \\
        --bind FIRST_NAME=first_name --bind MAILBOX_ADDRESS=mailbox_address --bind PASSWORD_LINK=link
    manage.py catalyst_load_private_template ... --apply --approval-ref <decision code>

The wording is the owner's and this repository is public, so it is read at run time from operator-given private paths
(a path inside this repository is refused) and is never printed, logged or stored anywhere but the template version
itself. The files use the first generation's token format (`correspondence.firstgen_wording`, format `tokens`): each
`{{UPPER_NAME}}` placeholder is replaced by the v2 variable `--bind` names for it, a literal `$` becomes `$$`, and a
token with no `--bind` is refused (nothing is invented or dropped). In the HTML part a token's value stands where the
token is, an href attribute included; the HTML is escaped when a value is substituted at send time
(`correspondence.rendering`), exactly as for every other version with an HTML part. Authoring comments in the HTML part
(`<!-- ... -->`, which a mail client never shows) are removed before conversion, so notes that mention a token do not
count as placeholders; conditional comments are left alone. Any `{{`, `{%` or `{#` left over is refused.

Allowed keys are listed in `KEYS`, each with the variables its sender may offer and those a version must place. For
`provisioning_welcome_link` the sender's own check runs too:
`provisioning.password_welcome.template_problem(version, "one_time_link")` (the link declared and placed, no password,
secret-bearing). The signed copies (`signed_copy_nda`, `signed_copy_user_agreement`; bbl.26) must place the link. All of
it runs on the converted version before anything is written, with the same structural rules the approval service applies
(`correspondence.rendering.check_version`); both the text and the HTML part must place the link.

Dry run by default: nothing is written and one JSON line reports the key, the version number that would be added, the
content digest, the variables, the secret-bearing flag and the lengths, never the wording. `--apply --approval-ref
<code>` adds the next version as a draft (not approved, not synthetic, the template's own secret-bearing flag), unless a
version with the same content digest exists already, in which case nothing is added (a second run is a no-op). Approving
stays with `approve_template_version` and its digest pin (the staff template screen). Exit 0; 1 when refused.
"""

import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max

from accounts import grants
from agreements import signed_copy
from correspondence import firstgen_wording as fg
from correspondence.models import MessageTemplate, MessageTemplateVersion
from correspondence.rendering import (
    TemplateRefused,
    check_version,
    placeholders,
    version_digest,
)
from provisioning import password_welcome
from provisioning.models import CredentialSetup

REPOSITORY = Path(__file__).resolve().parents[3]
KEYS = {
    password_welcome.LINK_TEMPLATE: {
        "variables": password_welcome.LINK_WELCOME_VARIABLES,
        "required": ("link",),
        "mode": CredentialSetup.Mode.ONE_TIME_LINK,
    },
    **{
        key: {"variables": signed_copy.VARIABLES, "required": ("link",)}
        for key in signed_copy.SEED.TEMPLATES
    },
}
APPROVAL_CODE = re.compile(r"[a-z0-9_.:-]{3,64}")
BIND = re.compile(r"([A-Z][A-Z0-9_]*)=([a-z_][a-z0-9_]*)")
TOKEN = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
# A comment that fills its own lines goes with its line end; one inside a line leaves the line as it was. A conditional
# comment (`<!--[if ...`) is not an authoring comment and stays.
HTML_COMMENT = re.compile(
    r"^[ \t]*<!--(?!\s*\[if).*?-->[ \t]*\n|<!--(?!\s*\[if).*?-->",
    re.DOTALL | re.MULTILINE,
)
IDENTIFIER_CHAR = re.compile(r"[A-Za-z0-9_]")
LEFTOVER = ("{{", "{%", "{#")


class Refused(Exception):
    """A reason code; never carries wording."""


def read_private(path: str, what: str) -> str:
    resolved = Path(path).expanduser().resolve()
    if resolved == REPOSITORY or REPOSITORY in resolved.parents:
        raise Refused(f"{what}_path_inside_repository")
    if not resolved.is_file():
        raise Refused(f"{what}_file_missing")
    data = resolved.read_bytes()
    if len(data) > fg.MAX_FILE_BYTES:
        raise Refused(f"{what}_file_too_large")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"{what}_file_not_utf8") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_binds(values, allowed) -> dict:
    binds = {}
    for raw in values or []:
        match = BIND.fullmatch(raw)
        if not match:
            raise Refused("bind_malformed")
        token, variable = match.groups()
        if token in binds:
            raise Refused("bind_duplicate_token")
        if variable == "password":
            raise Refused("password_variable_refused")
        if variable not in allowed:
            raise Refused("variable_outside_allow_list")
        binds[token] = variable
    if not binds:
        raise Refused("bind_missing")
    return binds


def convert(source: str, binds: dict, used: set) -> str:
    """`source` with each bound token a `$name` placeholder and every literal `$` doubled (the first-generation `tokens`
    conversion: `correspondence.firstgen_wording._placeholders`, which is applied to values already bound)."""
    unbound = sorted(set(TOKEN.findall(source)) - set(binds))
    if unbound:
        raise Refused(f"token_unbound:{','.join(unbound)}")
    escaped = source.replace("$", "$$")

    def replace(match):
        name = binds[match.group(1)]
        used.add(name)
        following = escaped[match.end() : match.end() + 1]
        return "${" + name + "}" if IDENTIFIER_CHAR.match(following) else "$" + name

    out = TOKEN.sub(replace, escaped)
    if any(marker in out for marker in LEFTOVER):
        raise Refused("unrecognized_template_construct")
    return (
        out if out.endswith("\n") else out + "\n"
    )  # the wire form ends every part with a line end


def build(
    options: dict, template: MessageTemplate
) -> tuple[MessageTemplateVersion, dict]:
    """The unsaved version and the facts to report, or `Refused`."""
    spec = KEYS[template.key]
    binds = parse_binds(options["bind"], spec["variables"])
    if bool(options["subject"]) == bool(options["subject_file"]):
        raise Refused("subject_needs_exactly_one_of_subject_or_subject_file")
    subject = options["subject"] or read_private(options["subject_file"], "subject")
    subject = subject.strip()
    if not subject or "\n" in subject or len(subject) > 200:
        raise Refused("subject_must_be_one_line_of_1_to_200_characters")
    if TOKEN.search(subject) or any(marker in subject for marker in LEFTOVER):
        raise Refused("placeholder_in_subject")
    used: set = set()
    text = convert(read_private(options["text_file"], "text"), binds, used)
    page, comments = "", 0
    if options["html_file"]:
        source = read_private(options["html_file"], "html")
        source, comments = HTML_COMMENT.subn("", source)
        page = convert(source, binds, used)
    version = MessageTemplateVersion(
        template=template,
        subject=subject,
        body_text=text,
        body_html=page,
        variables=sorted(used),
        secret_bearing=template.secret_bearing,
        synthetic=False,
        status=MessageTemplateVersion.Status.DRAFT,
        content_sha256=version_digest(subject, text, page),
    )
    missing = sorted(set(spec["required"]) - used)
    if missing:
        raise Refused(f"required_variable_missing:{','.join(missing)}")
    if "mode" in spec and (
        problem := password_welcome.template_problem(version, spec["mode"])
    ):
        raise Refused(problem)
    if not set(spec["required"]) <= placeholders(text):
        raise Refused("text_lacks_required_variable")
    if page and not set(spec["required"]) <= placeholders(page):
        raise Refused("html_lacks_required_variable")
    try:
        check_version(version)
    except TemplateRefused as exc:
        raise Refused(str(exc)) from None
    return version, {
        "variables": version.variables,
        "secret_bearing": version.secret_bearing,
        "subject_length": len(subject),
        "text_length": len(text),
        "html_length": len(page),
        "html_comments_removed": comments,
    }


class Command(BaseCommand):
    help = "Add a draft template version from private wording files (never approves, never prints wording)."

    def add_arguments(self, parser):
        parser.add_argument("--key", required=True, choices=sorted(KEYS))
        parser.add_argument("--subject", help="the static subject (or --subject-file)")
        parser.add_argument("--subject-file", help="a private file holding the subject")
        parser.add_argument(
            "--text-file", required=True, help="a private file: the plain-text part"
        )
        parser.add_argument(
            "--html-file", help="a private file: the HTML part (optional)"
        )
        parser.add_argument(
            "--bind",
            action="append",
            help="TOKEN=variable, e.g. PASSWORD_LINK=link (repeatable)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="report only; write nothing (the default)",
        )
        parser.add_argument(
            "--apply", action="store_true", help="add the draft (needs --approval-ref)"
        )
        parser.add_argument(
            "--approval-ref", help="the decision code that authorizes --apply"
        )

    def handle(
        self, *args, key, apply=False, dry_run=False, approval_ref=None, **options
    ):
        if apply and dry_run:
            raise CommandError("--apply and --dry-run exclude each other")
        ref = ""
        if apply:
            ref = grants.require_approval(approval_ref)
            if not APPROVAL_CODE.fullmatch(ref):
                raise CommandError(
                    "--approval-ref must be a decision code: 3 to 64 of a-z, 0-9, _ . : -"
                )
        elif approval_ref:
            raise CommandError("--approval-ref needs --apply")
        template = MessageTemplate.objects.filter(key=key).first()
        if template is None:
            raise CommandError(f"refused ({key}_missing): run the migrations first")
        try:
            version, facts = build(options, template)
        except Refused as exc:
            raise CommandError(f"refused, nothing written: {exc}") from None
        report = {
            "key": key,
            "sha256": version.content_sha256,
            "dry_run": not apply,
            **facts,
        }
        with transaction.atomic():
            # No row lock (the app login may not lock templates): (template, version) is unique, so a racing second
            # run fails on insert and adds nothing.
            found = MessageTemplateVersion.objects.filter(
                template=template, content_sha256=version.content_sha256
            ).first()
            if found is not None:
                report.update(
                    version=found.version, status=str(found.status), added=False
                )
            else:
                number = (
                    MessageTemplateVersion.objects.filter(template=template).aggregate(
                        n=Max("version")
                    )["n"]
                    or 0
                ) + 1
                report.update(
                    version=number, status="draft", added=False, would_add=True
                )
                if apply:
                    version.version = number
                    version.save()
                    report.update(added=True, approval_ref=ref)
                    del report["would_add"]
        self.stdout.write(json.dumps(report, sort_keys=True))
