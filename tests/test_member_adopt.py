"""dy7.5: attaching existing first-generation members to v2 as active member cases (owner decision 211.7.6, 2026-11-21).

Synthetic only: a first-generation database built in its own schema (tests/firstgen_v1.py) holding one imported case
and completed User Agreement captures of people outside any case, imported by `catalyst_import_v1`, then the owner-run
`catalyst_member_adopt` over a private input file written to the test's temporary directory. Every person, address,
envelope id and mailbox name is invented.

Proved: an accepted entry becomes an active, paused application with one adoption event, the member-on-file record
and, for an existing mailbox, a live reservation with an active checklist request; nothing is queued or sent and the
import records are untouched; a re-run reports unchanged and creates nothing; a dry run writes nothing and sees the
same refusals; every refusal is a code and leaves nothing behind; the output and the log carry no address, name or
envelope id; the adopted cases are on the staff screens and in the health counts; and erasure preserves the adoption pause and historical agreement evidence pending authorized review.
"""

import json
import os
import sys
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse

from agreements.models import AgreementInstance, AgreementTemplateVersion, AgreementType
from applications.models import Application, ApplicationEvent, MemberAgreementOnFile
from config import system_health
from correspondence import staff_actions
from correspondence.models import ApprovedMessage, OutboundMessage
from erasure import service
from firstgen import adoption
from firstgen.models import ImportedRecord
from provisioning.models import AddressReservation, ProvisioningRequest
from tests.firstgen_v1 import V1
from tests.support import manage_as_owner, run
from tests.test_agreements import grant
from tests.test_agreements import a, c, d, ev, g  # noqa: F401 (agreement fixture chain)
from tests.test_erasure import decided, erase, owner_scan  # noqa: F401  (decided is a fixture)
from tests.test_inbound import mailbox, p2, ready, tls  # noqa: F401 (isolated mail fixtures)
from tests.test_outbound import staff
from tests.test_onboarding_sources import adoption_estate, publisher_estate  # noqa: F401
from workflow.models import AutomationPause, PendingAction

DOMAIN = "members.example.test"
CASEY = (
    "Casey Imported",
    "casey.imported@example.test",
)  # a first-generation case: known to v2 after the import
ZEPH = ("Zephyrine Adoptee", "zephyrine.adoptee@example.test", "zephyrine")
QUILL = ("Quillon Adoptee", "quillon.adoptee@example.test")
OUTSIDE = (
    "envelope-outside-zeph",
    "envelope-outside-quill",
    "envelope-outside-third",
    "envelope-outside-fourth",
)
RECORDER = "owner probe"


@pytest.fixture
def v1(privileged_reset):
    db = V1(privileged_reset.connect("owner", autocommit=True))
    try:
        yield db
    finally:
        db.drop()


@pytest.fixture
def snapshot(v1):
    """One imported active case with its own completed User Agreement capture, and four completed User Agreement
    captures outside any case (the pilot signers), as the first generation stored them."""
    case = v1.case("active", CASEY[0], CASEY[1], reference="CAT-AC00-0001", hours=0)
    v1.event(case, None, "requested", "created", 0)
    nda = v1.agreement(case, "nda", "durable", 2)
    ua = v1.agreement(case, "user_agreement", "completed", 3)
    v1.insert(
        "ua_details_capture",
        envelope_id="envelope-of-the-case",
        case_id=case,
        agreement_id=ua,
        outcome="service_details",
        completed_at=v1.at(4),
        first_seen_at=v1.at(4),
        updated_at=v1.at(4),
    )
    for n, envelope in enumerate(OUTSIDE):
        v1.insert(
            "ua_details_capture",
            envelope_id=envelope,
            outcome="written",
            signer_email_sha256=f"{n}" * 64,
            display_name=f"Outside Person {n}",
            mailing_address=f"{n} Outside Road",
            completed_at=v1.at(10 + n),
            first_seen_at=v1.at(10 + n),
            updated_at=v1.at(10 + n),
        )
    manage_as_owner(
        "catalyst_import_v1", "--source-dsn", v1.dsn, "--run-by", "owner probe"
    )
    assert ImportedRecord.objects.filter(
        v1_table="ua_details_capture", application__isnull=True
    ).count() == len(OUTSIDE)
    return SimpleNamespace(
        case_nda=f"envelope_{nda.lower()}", case_ua=f"envelope_{ua.lower()}"
    )


def entry(name=ZEPH[0], email=ZEPH[1], envelope=OUTSIDE[0], **extra):
    return {
        "email": email,
        "display_name": name,
        "user_agreement_envelope_id": envelope,
        "user_agreement_version": "ua-v2.4",
        **extra,
    }


def zeph(**extra):
    fields = {
        "nda_envelope_id": "nda-envelope-zeph",
        "nda_version": "nda-v1.1",
        "mailbox_local_part": ZEPH[2],
        **extra,
    }
    email = fields.pop("email", ZEPH[1])
    return entry(email=email, **fields)


def write(tmp_path, entries, name="members.json"):
    path = tmp_path / name
    path.write_text(json.dumps({"members": entries}))
    return str(path)


def publish_synthetic_receipt(
    protected, candidate, *, missing_claims=0, last_missing_claim=None
):
    import time
    from workflow import onboarding_receipts

    now = int(time.time())
    parsed = adoption.parse(candidate)
    capture = ImportedRecord.objects.get(
        v1_table="ua_details_capture", data__envelope_id=parsed.ua_envelope
    )
    effect = "historical_member_adoption"
    missing = adoption._missing_envelope_claims()
    assert missing.count() == missing_claims
    assert (
        missing.order_by("-pk").values_list("pk", flat=True).first()
        == last_missing_claim
    )
    live = MemberAgreementOnFile.objects.filter(
        email_key=parsed.key, superseded_at__isnull=True
    ).first()
    scope = onboarding_receipts.digest(
        adoption._scope(parsed, DOMAIN, capture, None, None, live)
    )
    observations = {
        source: {
            "scope": scope,
            "finding": finding,
            "receipt_sha256": onboarding_receipts.digest([source, scope]),
            "observed_at": now,
            "expires_at": now + 240,
        }
        for source, finding in onboarding_receipts.required_findings(effect).items()
    }
    path = protected / (scope + ".json")
    path.write_text(json.dumps(observations))
    path.chmod(0o600)


def adopt(path, *extra, recorder=RECORDER, domain=DOMAIN, receipt_directory=None):
    """The command as the owner, whatever its exit status. Returns (process, report or None)."""
    from django.conf import settings
    from django.db import connection

    args = ["catalyst_member_adopt", "--input", path, "--recorded-by", recorder, *extra]
    if domain is not None:
        args += ["--mailbox-domain", domain]
    if receipt_directory is not None:
        # Exercise the real receipt requirement with only synthetic addresses,
        # isolated PostgreSQL and a temporary custodian. No service configuration changes.
        args = [
            "shell",
            "--verbosity",
            "0",
            "-c",
            (
                "from pathlib import Path; import os; from workflow import onboarding_guard; "
                "from django.core.management import call_command; from django.test import override_settings; "
                f"onboarding_guard.DIRECTORY = Path({str(receipt_directory)!r}); "
                "onboarding_guard.TRUSTED_UID = os.getuid(); "
                f"override_settings(CATALYST_ENV='development')(call_command)(*{args!r})"
            ),
        ]
    result = run(
        [sys.executable, "manage.py", *args],
        CATALYST_DB_NAME=connection.settings_dict["NAME"],
        CATALYST_DB_USER=settings.CATALYST_DB_ROLES["owner"],
        CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
    )
    return result, json.loads(result.stdout) if result.stdout.strip() else None


def imported_records():
    return sorted(
        ImportedRecord.objects.values_list(
            "pk", "v1_table", "v1_id", "application_id", "data", "target"
        )
    )


def assert_private(result, *values):
    text = (result.stdout + result.stderr).lower()
    for value in values:
        assert value.lower() not in text, value


# --- the happy path -----------------------------------------------------------------------------------------------


def test_dy7_5_an_existing_member_becomes_an_active_paused_case_with_agreements_on_file_and_mailbox_reserved(
    snapshot, tmp_path
):
    before = imported_records()
    pauses_before = system_health.aged_waits_health()["pauses"]["waiting"]
    result, report = adopt(
        write(tmp_path, [zeph(), entry(*QUILL, envelope=OUTSIDE[1])])
    )
    assert result.returncode == 0, result.stderr
    assert report["dry_run"] is False and report["counts"] == {
        "adopted": 2,
        "unchanged": 0,
        "refused": 0,
    }
    assert report["queued"] == 0 and report["sent"] == 0 and report["refusals"] == {}
    assert report["created"] == {
        "applications.Application": 2,
        "applications.ApplicationEvent": 2,
        "applications.MemberAgreementOnFile": 2,
        "provisioning.AddressReservation": 1,
        "provisioning.ProvisioningRequest": 1,
        "workflow.AutomationPause": 2,
    }
    assert [e["index"] for e in report["entries"]] == [0, 1]
    app = Application.objects.get(email_key=ZEPH[1])
    assert report["entries"][0] == {
        "index": 0,
        "outcome": "adopted",
        "public_ref": str(app.public_ref),
        "reference": app.reference,
    }
    assert (app.stage, app.display_name, app.contact_verified_at) == (
        "active",
        ZEPH[0],
        None,
    )
    assert app.reference.startswith("CAT-") and not app.versions.exists()
    from config.onboarding_outcomes import report as onboarding_report

    day = app.created_at.date()
    cohort = onboarding_report(day, day + timedelta(days=1))
    assert cohort["origins"]["adopted"] == 2
    assert cohort["confirmed_intake_profiles"] == 0
    assert (
        cohort["native_core_completed"]
        == cohort["routine_chain_without_recorded_staff"]
        == 0
    )

    # One adoption event, linking the import record that proved the envelope.
    event = ApplicationEvent.objects.get(application=app)
    proof = ImportedRecord.objects.get(v1_table="ua_details_capture", v1_id=OUTSIDE[0])
    assert (event.kind, event.actor_type, event.actor_ref) == (
        adoption.EVENT,
        "system",
        adoption.ACTOR,
    )
    assert event.data["ua_record"] == proof.pk and event.data["recorded_by"] == RECORDER
    assert (
        event.data["ua_version"],
        event.data["nda_version"],
        event.data["nda_record"],
    ) == ("ua-v2.4", "nda-v1.1", None)
    # Agreements on file: nobody is asked to sign again.
    on_file = MemberAgreementOnFile.objects.get(
        email_key=ZEPH[1], superseded_at__isnull=True
    )
    assert (on_file.covers, on_file.recorded_by) == (
        {"nda": "nda-v1.1", "user_agreement": "ua-v2.4"},
        RECORDER,
    )
    assert MemberAgreementOnFile.objects.get(email_key=QUILL[1]).covers == {
        "user_agreement": "ua-v2.4"
    }
    # Nothing automatic: a system pause on each.
    for person in (app, Application.objects.get(email_key=QUILL[1])):
        pause = AutomationPause.objects.get(
            subject_type="application", subject_id=person.public_ref
        )
        assert pause.actor_ref == adoption.ACTOR
    # The existing mailbox: a live reservation and an active checklist request, so v2 never reserves or creates it.
    reservation = AddressReservation.objects.get(application=app)
    assert (
        reservation.local_part,
        reservation.domain,
        reservation.basis,
        reservation.released_at,
    ) == (ZEPH[2], DOMAIN, "reviewed_exception", None)
    request = ProvisioningRequest.objects.get(application=app)
    assert (
        request.reservation_id,
        request.method,
        request.status,
        request.approved_by,
    ) == (reservation.pk, "checklist", "active", f"owner:{RECORDER}")
    assert not AddressReservation.objects.filter(
        application__email_key=QUILL[1]
    ).exists()
    # Nothing queued, nothing sent, the import records untouched.
    assert not PendingAction.objects.exists()
    assert not OutboundMessage.objects.exists() and not ApprovedMessage.objects.exists()
    assert imported_records() == before
    # No address, name or envelope id in the output or the log; the log names the recorder.
    assert_private(
        result,
        ZEPH[0],
        ZEPH[1],
        QUILL[0],
        QUILL[1],
        OUTSIDE[0],
        OUTSIDE[1],
        "nda-envelope-zeph",
        "@",
    )
    assert f"by {RECORDER}: 2 adopted, 0 unchanged, 0 refused" in result.stderr
    # The health counts see the two new pauses, as they see the import's.
    assert system_health.aged_waits_health()["pauses"]["waiting"] == pauses_before + 2


def test_dy7_5_adopted_members_are_listed_on_the_staff_screens(
    snapshot, tmp_path, privileged_reset
):
    result, _ = adopt(write(tmp_path, [zeph()]))
    assert result.returncode == 0, result.stderr
    app = Application.objects.get(email_key=ZEPH[1])
    viewer = staff(SimpleNamespace(committed=privileged_reset), "adoption-viewer")
    privileged_reset.connect("owner", autocommit=True).execute(
        "INSERT INTO accounts_user_user_permissions (user_id, permission_id) SELECT %s, id FROM auth_permission",
        [viewer.pk],
    )
    browser = Client()
    browser.force_login(viewer)
    listing = browser.get(
        reverse("correspondence_staff:applications"), {"show": "paused"}
    )
    assert listing.status_code == 200
    page = listing.content.decode()
    assert ZEPH[0] in page and str(app.public_ref) in page
    for path in (
        reverse("correspondence_staff:application", args=[app.public_ref]),
        reverse("provisioning_staff:provisioning", args=[app.public_ref]),
        reverse("agreements_staff:agreements", args=[app.public_ref]),
    ):
        assert browser.get(path).status_code == 200, path


# --- idempotence and the dry run ----------------------------------------------------------------------------------


def test_dy7_5_a_re_run_reports_unchanged_and_creates_nothing_and_a_different_entry_is_refused(
    snapshot, tmp_path
):
    path = write(tmp_path, [zeph(), entry(*QUILL, envelope=OUTSIDE[1])])
    assert adopt(path)[0].returncode == 0
    rows = (
        Application.objects.count(),
        ApplicationEvent.objects.count(),
        MemberAgreementOnFile.objects.count(),
        AutomationPause.objects.count(),
        AddressReservation.objects.count(),
        ProvisioningRequest.objects.count(),
    )
    result, report = adopt(path, recorder="someone else")
    assert result.returncode == 0, result.stderr
    assert (
        report["counts"] == {"adopted": 0, "unchanged": 2, "refused": 0}
        and report["created"] == {}
    )
    assert report["entries"][0]["public_ref"] == str(
        Application.objects.get(email_key=ZEPH[1]).public_ref
    )
    assert (
        Application.objects.count(),
        ApplicationEvent.objects.count(),
        MemberAgreementOnFile.objects.count(),
        AutomationPause.objects.count(),
        AddressReservation.objects.count(),
        ProvisioningRequest.objects.count(),
    ) == rows
    # The address typed differently is the same person; a changed entry for them is refused, never applied.
    result, report = adopt(
        write(
            tmp_path,
            [zeph(email=ZEPH[1].upper()), zeph(nda_version="nda-v2.0")],
            "again.json",
        )
    )
    assert result.returncode == 1
    assert [e["outcome"] for e in report["entries"]] == ["unchanged", "refused"]
    assert report["entries"][1]["code"] == "adopted_with_different_input"
    assert (
        MemberAgreementOnFile.objects.get(email_key=ZEPH[1]).covers["nda"] == "nda-v1.1"
    )


def test_dy7_5_a_dry_run_writes_nothing_and_sees_the_refusals_a_real_run_sees(
    snapshot, tmp_path
):
    before = (
        Application.objects.count(),
        ApplicationEvent.objects.count(),
        MemberAgreementOnFile.objects.count(),
        AutomationPause.objects.count(),
        AddressReservation.objects.count(),
        ProvisioningRequest.objects.count(),
    )
    records = imported_records()
    # The second entry repeats the first person differently: refused, because the first, earlier in the same run,
    # adopted them.
    path = write(
        tmp_path,
        [
            zeph(),
            entry(ZEPH[0], ZEPH[1], OUTSIDE[1]),
            entry(*QUILL, envelope=OUTSIDE[1]),
        ],
    )
    dry, dry_report = adopt(path, "--dry-run")
    assert dry.returncode == 1 and dry_report["dry_run"] is True
    assert dry_report["counts"] == {"adopted": 2, "unchanged": 0, "refused": 1}
    assert dry_report["refusals"] == {"adopted_with_different_input": 1}
    assert "dry run by owner probe" in dry.stderr
    assert (
        Application.objects.count(),
        ApplicationEvent.objects.count(),
        MemberAgreementOnFile.objects.count(),
        AutomationPause.objects.count(),
        AddressReservation.objects.count(),
        ProvisioningRequest.objects.count(),
    ) == before
    assert imported_records() == records and not PendingAction.objects.exists()
    real, real_report = adopt(path)
    assert real.returncode == 1
    assert [(e["outcome"], e.get("code")) for e in real_report["entries"]] == [
        (e["outcome"], e.get("code")) for e in dry_report["entries"]
    ]
    assert real_report["created"] == dry_report["created"]


# --- refusals -----------------------------------------------------------------------------------------------------


def test_dy7_5_every_refusal_is_a_code_and_leaves_nothing_behind(
    snapshot, tmp_path, privileged_reset
):
    owner = privileged_reset.connect("owner", autocommit=True)
    # An address invited in v2 with a different agreement record on file: the adoption's record is refused and the
    # application it began is rolled back with it.
    invited = "invited.member@example.test"
    owner.execute(
        "INSERT INTO applications_invitation (public_id, email_key, issued_by, note, issued_at, expires_at)"
        " VALUES (gen_random_uuid(), %s, 'test owner', '', now(), now() + interval '1 day')",
        [invited],
    )
    manage_as_owner(
        "catalyst_member_on_file",
        invited,
        "--nda",
        "nda-v0.9",
        "--completion-verified",
        "--recorded-by",
        "owner probe",
    )
    # An envelope v2 already holds as an agreement instance of a case.
    casey = Application.objects.get(email_key=CASEY[1])
    version = AgreementTemplateVersion.objects.create(
        agreement_type=AgreementType.objects.get(key="nda"),
        version=99,
        provider_template_ref="tmpl-99",
        provider_template_number=99,
        recipient_slots={"SIGNER:1": 1},
        pdf_sha256="0" * 64,
    )
    owner.execute(
        "UPDATE agreements_agreementtemplateversion SET status = 'approved', approved_by = 'test owner',"
        " approved_at = now() WHERE id = %s",
        [version.pk],
    )
    instance = AgreementInstance.objects.create(
        application=casey,
        agreement_type=version.agreement_type,
        template_version=version,
        external_key="onb-synthetic-99",
    )
    AgreementInstance.objects.filter(pk=instance.pk).update(envelope_id=OUTSIDE[3])
    cases = [  # (entry, expected code); entry 0 is adopted first, so the later ones can collide with it
        (zeph(), None),
        ("not an object", "entry_not_an_object"),
        (
            {
                **entry(email="x1@example.test", envelope=OUTSIDE[1]),
                "phone": "+15555550100",
            },
            "unknown_field",
        ),
        (
            {k: v for k, v in entry(email="x2@example.test").items() if k != "email"},
            "missing_email",
        ),
        (entry(name="  ", email="x3@example.test"), "missing_display_name"),
        (
            {
                k: v
                for k, v in entry(email="x4@example.test").items()
                if k != "user_agreement_envelope_id"
            },
            "missing_user_agreement_envelope_id",
        ),
        (
            entry(email="x5@example.test", user_agreement_version=""),
            "missing_user_agreement_version",
        ),
        (entry(email="not-an-address"), "not_an_email_address"),
        (entry(email="x6@example.test", display_name=12), "display_name_not_text"),
        (entry(name="n" * 201, email="x7@example.test"), "display_name_too_long"),
        (
            entry(email="x8@example.test", envelope="../envelope"),
            "user_agreement_envelope_id_malformed",
        ),
        (
            entry(
                email="x9@example.test",
                user_agreement_version="https://example.test/ua.pdf",
            ),
            "user_agreement_version_label_not_a_plain_label",
        ),
        (
            entry(email="x10@example.test", nda_envelope_id="nda env"),
            "nda_envelope_id_malformed",
        ),
        (
            entry(email="x11@example.test", nda_envelope_id="nda-envelope-x11"),
            "missing_nda_version",
        ),
        (
            entry(
                email="x12@example.test",
                envelope=OUTSIDE[1],
                nda_envelope_id=OUTSIDE[1],
                nda_version="nda-v1.1",
            ),
            "nda_envelope_is_the_user_agreement",
        ),
        (
            entry(email="x13@example.test", mailbox_local_part="bad..name"),
            "mailbox_name_not_reservable",
        ),
        (entry(*CASEY, envelope=OUTSIDE[1]), "address_known_to_v2"),
        (
            entry(email="x14@example.test", envelope="envelope-nobody-saw"),
            "envelope_not_in_first_generation_snapshot",
        ),
        (
            entry(email="x15@example.test", envelope="envelope-of-the-case"),
            "envelope_attached_to_a_case",
        ),
        (
            entry(email="x16@example.test", envelope=snapshot.case_ua),
            "envelope_attached_to_a_case",
        ),
        (
            entry(email="x17@example.test", envelope=OUTSIDE[3]),
            "envelope_owned_by_a_v2_case",
        ),
        (
            entry(email="x18@example.test", envelope=OUTSIDE[0]),
            "envelope_already_adopted",
        ),
        (
            entry(
                email="x19@example.test",
                envelope=OUTSIDE[1],
                nda_envelope_id=snapshot.case_nda,
                nda_version="nda-v1.1",
            ),
            "nda_envelope_attached_to_a_case",
        ),
        (
            entry(
                email="x20@example.test",
                envelope=OUTSIDE[1],
                nda_envelope_id="nda-envelope-zeph",
                nda_version="nda-v1.1",
            ),
            "nda_envelope_already_adopted",
        ),
        (
            entry(
                email="x21@example.test",
                envelope=OUTSIDE[1],
                mailbox_local_part=ZEPH[2].upper(),
            ),
            "mailbox_already_reserved",
        ),
        (
            entry(name="Ada Other", email=invited, envelope=OUTSIDE[2]),
            "member_on_file_different_record_needs_correct",
        ),
        (
            entry(
                name=CASEY[0].upper(),
                email="other-casey@example.test",
                envelope=OUTSIDE[2],
            ),
            "name_matches_existing_case_needs_review",
        ),
    ]
    before = imported_records()
    result, report = adopt(write(tmp_path, [raw for raw, _ in cases]))
    assert result.returncode == 1 and "entries refused" in result.stderr
    got = [(e["outcome"], e.get("code")) for e in report["entries"]]
    assert got == [("adopted", None)] + [("refused", code) for _, code in cases[1:]], (
        got
    )
    assert report["counts"] == {"adopted": 1, "unchanged": 0, "refused": len(cases) - 1}
    # Only the first person was written; every refused entry left nothing.
    assert list(
        Application.objects.exclude(email_key=CASEY[1]).values_list(
            "email_key", flat=True
        )
    ) == [ZEPH[1]]
    assert MemberAgreementOnFile.objects.get(email_key=invited).covers == {
        "nda": "nda-v0.9"
    }
    assert (
        AddressReservation.objects.count() == 1 and not PendingAction.objects.exists()
    )
    assert imported_records() == before
    assert_private(
        result,
        ZEPH[1],
        CASEY[1],
        invited,
        "x1@",
        OUTSIDE[0],
        OUTSIDE[3],
        snapshot.case_ua,
        "@",
    )
    # Without a mailbox domain a mailbox entry is refused, and a mailbox-less entry still goes through.
    result, report = adopt(
        write(
            tmp_path,
            [
                entry(*QUILL, envelope=OUTSIDE[1], mailbox_local_part="quillon"),
                entry(*QUILL, envelope=OUTSIDE[1]),
            ],
            "nodomain.json",
        ),
        domain="",
    )
    assert [(e["outcome"], e.get("code")) for e in report["entries"]] == [
        ("refused", "mailbox_domain_not_configured"),
        ("adopted", None),
    ]


def test_dy7_5_the_command_refuses_a_bad_input_file_a_bad_recorder_and_any_login_but_the_owner(
    snapshot, tmp_path
):
    with pytest.raises(CommandError, match="not_the_owner"):
        call_command(
            "catalyst_member_adopt",
            "--input",
            write(tmp_path, [zeph()]),
            "--recorded-by",
            RECORDER,
        )
    secret = tmp_path / "broken.json"
    secret.write_text('{"members": [{"email": "leak.probe@example.test", ')
    bad_files = {
        "input_unreadable": str(tmp_path / "missing.json"),
        "input_unreadable ": str(secret),
        "input_not_a_member_list": str(tmp_path / "list.json"),
        "input_empty": write(tmp_path, [], "empty.json"),
    }
    (tmp_path / "list.json").write_text(json.dumps([zeph()]))
    for code, path in bad_files.items():
        result, report = adopt(path)
        assert (
            result.returncode != 0
            and f"({code.strip()})" in result.stderr
            and report is None
        ), (code, result.stderr)
        assert_private(result, "leak.probe")
    result, _ = adopt(write(tmp_path, [zeph()]), recorder="owner@example.test")
    assert result.returncode != 0 and "(recorded_by_not_a_plain_label)" in result.stderr
    assert not Application.objects.filter(email_key=ZEPH[1]).exists()
    # Standard input works as the file.
    import subprocess

    from django.conf import settings
    from django.db import connection

    from tests.support import ROOT, child_env

    piped = subprocess.run(
        [
            sys.executable,
            "manage.py",
            "catalyst_member_adopt",
            "--input",
            "-",
            "--recorded-by",
            RECORDER,
            "--mailbox-domain",
            DOMAIN,
            "--dry-run",
        ],
        cwd=ROOT,
        input=json.dumps({"members": [zeph()]}),
        capture_output=True,
        text=True,
        timeout=60,
        env=child_env(
            CATALYST_DB_NAME=connection.settings_dict["NAME"],
            CATALYST_DB_USER=settings.CATALYST_DB_ROLES["owner"],
            CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
        ),
    )
    assert piped.returncode == 0, piped.stderr
    assert (
        json.loads(piped.stdout)["counts"]["adopted"] == 1
        and not Application.objects.filter(email_key=ZEPH[1]).exists()
    )


def test_dy7_5_parse_checks_each_entry_without_the_database():
    parsed = adoption.parse(
        {
            **zeph(),
            "email": "  Zephyrine.Adoptee@Example.TEST ",
            "mailbox_local_part": "Zephyrine",
        }
    )
    assert (parsed.key, parsed.local_part, parsed.nda_version) == (
        ZEPH[1],
        ZEPH[2],
        "nda-v1.1",
    )
    assert (
        parsed.digest(DOMAIN)
        == adoption.parse(zeph()).digest(DOMAIN)
        != adoption.parse(zeph()).digest("other.test")
    )
    assert adoption.parse(entry()).covers() == {
        "nda": None,
        "user_agreement": "ua-v2.4",
    }
    for raw, code in (
        ([], "entry_not_an_object"),
        ({**entry(), "email": 5}, "email_not_text"),
        (entry(email="a" * 330 + "@example.test"), "address_too_long"),
        # #207 review: a typed address over the column limit whose normalized key is shorter (NFKC composes
        # "e" + combining acute into one character) is refused before the insert, not by the database.
        (entry(email="e\u0301" * 170 + "@example.test"), "address_too_long"),
        (
            entry(user_agreement_version="NDA 0123456789ABCDEFGHIJ"),
            "user_agreement_version_label_looks_like_an_identifier",
        ),
    ):
        with pytest.raises(adoption.Refused, match=f"^{code}$"):
            adoption.parse(raw)


def test_dy7_5_an_envelope_already_adopted_in_either_role_is_refused_in_both_gates(
    snapshot, v1, tmp_path
):
    """#207 review: an envelope used as one person's NDA cannot be another's User Agreement, and the reverse."""
    first = entry(
        *QUILL,
        envelope=OUTSIDE[1],
        nda_envelope_id="historical-nda-later-claimed-as-ua",
        nda_version="nda-v1.1",
    )
    assert adopt(write(tmp_path, [first]))[0].returncode == 0
    # A contradictory capture arrived later. The original attachment could not
    # have used a known User Agreement as its NDA.
    v1.insert(
        "ua_details_capture",
        envelope_id=first["nda_envelope_id"],
        outcome="written",
        completed_at=v1.at(20),
        first_seen_at=v1.at(20),
        updated_at=v1.at(20),
    )
    manage_as_owner("catalyst_import_v1", "--source-dsn", v1.dsn, "--run-by", RECORDER)
    result, report = adopt(
        write(
            tmp_path,
            [
                entry(
                    email="role-ua@example.test",
                    envelope="historical-nda-later-claimed-as-ua",
                ),
                entry(
                    email="role-nda@example.test",
                    envelope=OUTSIDE[3],
                    nda_envelope_id=OUTSIDE[1],
                    nda_version="nda-v1.1",
                ),
            ],
            "roles.json",
        )
    )
    assert result.returncode == 1
    assert [e.get("code") for e in report["entries"]] == [
        "envelope_already_adopted",
        "nda_envelope_already_adopted",
    ]


def test_member_adoption_refuses_current_and_superseded_confirmed_addresses(
    snapshot, mailbox, runtime_agent, tmp_path
):
    from correspondence.messages import verified_address
    from correspondence.models import AddressChange
    from tests.mail_proof_helpers import confirm_delivered
    from tests.test_inbound import collect, reply, sent_question

    addresses = ["first-alias@example.test", "current-alias@example.test"]
    for address in addresses:
        _, original = sent_question(mailbox)
        mailbox.imap.deliver(reply(original, sender=address))
        collect()
        change = AddressChange.objects.get(application=mailbox.app, new_address=address)
        confirm_delivered(mailbox, change.verified_request)
        confirm_delivered(mailbox, change.new_address_challenge)
        assert verified_address(mailbox.app) == address

    entries = [
        entry(name=f"Different name {i}", email=address.upper(), envelope=OUTSIDE[i])
        for i, address in enumerate(addresses)
    ]
    before = PendingAction.objects.count(), len(mailbox.server.messages)
    result, report = adopt(write(tmp_path, entries))
    assert result.returncode == 1
    assert report["refusals"] == {"address_known_to_v2": 2}
    assert report["created"] == {}
    assert not Application.objects.filter(email_key__in=addresses).exists()
    assert not ApplicationEvent.objects.filter(kind=adoption.EVENT).exists()
    assert verified_address(mailbox.app) == addresses[-1]
    assert (PendingAction.objects.count(), len(mailbox.server.messages)) == before


def test_concurrent_adoptions_with_distinct_user_agreements_claim_one_unrecorded_nda(
    snapshot, privileged_reset, tmp_path
):
    from concurrent.futures import ThreadPoolExecutor
    from tests.test_intake import wait_for_waiters

    shared_nda = "synthetic-nda-outside-import"
    assert not adoption._records(shared_nda).exists()
    paths = [
        write(
            tmp_path,
            [entry(name, email, ua, nda_envelope_id=shared_nda, nda_version="nda-v1")],
            f"case-{i}.json",
        )
        for i, (name, email, ua) in enumerate(
            [(ZEPH[0], ZEPH[1], OUTSIDE[0]), (QUILL[0], QUILL[1], OUTSIDE[1])]
        )
    ]
    # Let both owner commands enter their transactions, then release the event-write
    # gate. Without serialized ownership both can pass the check before either commits.
    monitor = privileged_reset.connect("owner", autocommit=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        with privileged_reset.connect("owner") as holder:
            holder.execute("LOCK TABLE applications_applicationevent IN SHARE MODE")
            futures = [pool.submit(adopt, path) for path in paths]
            wait_for_waiters(monitor, expected=2)
        results = [future.result(timeout=60) for future in futures]
    assert sorted(result.returncode for result, _ in results) == [0, 1]
    assert [report["refusals"] for result, report in results if result.returncode] == [
        {"nda_envelope_already_adopted": 1}
    ]
    adopted = ApplicationEvent.objects.get(kind=adoption.EVENT)
    assert adopted.data["nda_envelope_id"] == shared_nda
    assert adopted.data["nda_record"] is None
    assert Application.objects.filter(email_key__in=[ZEPH[1], QUILL[1]]).count() == 1
    assert not PendingAction.objects.exists() and not OutboundMessage.objects.exists()


def test_dy7_5_the_proving_record_is_locked_before_the_adoption_check():
    """#207 review: proof() locks the proving import record (SELECT ... FOR UPDATE) before it looks for an earlier
    adoption, so a concurrent run waits and then sees the committed event. FOR UPDATE needs the owner role the command
    runs as (the end-to-end adoption tests exercise it); the application role used here cannot take the lock, so the
    order is checked in the source."""
    import inspect

    source = inspect.getsource(adoption.proof)
    assert "select_for_update()" in source
    assert source.index("select_for_update()") < source.index(
        "ApplicationEvent.objects"
    )


# --- erasure ------------------------------------------------------------------------------------------------------


def test_fresh_adoption_requires_independent_history_and_respects_restore_hold(
    snapshot, tmp_path, privileged_reset
):
    from tests.support import place_restore_hold

    protected = tmp_path / "isolated-owner-receipts"
    protected.mkdir(mode=0o700)
    first, second = zeph(), entry(*QUILL, envelope=OUTSIDE[1])
    assert not ApplicationEvent.objects.filter(kind=adoption.EVENT).exists()
    before = Application.objects.count()
    result, report = adopt(write(tmp_path, [first]), receipt_directory=protected)
    assert result.returncode == 1 and report["refusals"] == {
        "onboarding_history_unverified": 1
    }
    assert Application.objects.count() == before

    # Existing matching contractual evidence on file remains valid for a
    # separately verified, paused historical attachment. It cannot clear it alone.
    with privileged_reset.connect("owner", autocommit=True) as owner:
        owner.execute(
            "INSERT INTO applications_invitation (public_id, email_key, issued_by, note, issued_at, expires_at)"
            " VALUES (gen_random_uuid(), %s, 'test owner', '', now(), now() + interval '1 day')",
            [ZEPH[1]],
        )
    manage_as_owner(
        "catalyst_member_on_file",
        ZEPH[1],
        "--nda",
        "nda-v1.1",
        "--user-agreement",
        "ua-v2.4",
        "--completion-verified",
        "--recorded-by",
        RECORDER,
    )
    existing = MemberAgreementOnFile.objects.get(email_key=ZEPH[1])
    for candidate in [first, second]:
        publish_synthetic_receipt(protected, candidate)
    result, report = adopt(write(tmp_path, [first]), receipt_directory=protected)
    assert result.returncode == 0 and report["counts"]["adopted"] == 1
    assert MemberAgreementOnFile.objects.get(email_key=ZEPH[1]).pk == existing.pk

    hold = place_restore_hold()
    result, report = adopt(
        write(tmp_path, [first, second]), receipt_directory=protected
    )
    assert result.returncode == 1 and report["counts"] == {
        "adopted": 0,
        "unchanged": 1,
        "refused": 1,
    }
    assert report["refusals"] == {"restore_hold": 1} and report["created"] == {}
    assert AutomationPause.objects.filter(pk=hold).exists()
    assert not Application.objects.filter(email_key=QUILL[1]).exists()
    assert Application.objects.count() == before + 1
    assert not PendingAction.objects.exists() and not OutboundMessage.objects.exists()


def test_dy7_5_erasing_an_adopted_member_clears_everything_the_adoption_wrote(
    snapshot, v1, tmp_path, privileged_reset, decided
):  # noqa: F811
    result, _ = adopt(write(tmp_path, [zeph()]))
    assert result.returncode == 0, result.stderr
    app = Application.objects.get(email_key=ZEPH[1])
    owner = privileged_reset.connect("owner", autocommit=True)
    markers = (ZEPH[0], ZEPH[1], ZEPH[2])
    before = owner_scan(owner, *markers)
    assert {key.split(":")[0] for key in before} >= {
        "applications_application",
        "applications_memberagreementonfile",
        "provisioning_addressreservation",
    }, before
    owner.execute(
        "UPDATE applications_application SET stage = 'closed' WHERE id = %s", [app.pk]
    )  # erasure needs it
    with pytest.raises(service.Refused, match="protective_hold"):
        erase(privileged_reset, app.public_ref)
    assert owner_scan(owner, *markers) == before
    assert AutomationPause.objects.filter(subject_id=app.public_ref).exists()

    env = SimpleNamespace(committed=privileged_reset)
    reviewer = staff(env, "adoption-privacy-reviewer")
    grant(env, reviewer, "resume_automation")
    grant(env, reviewer, "decide_uncertain_send")
    staff_actions.resume(app.pk, reviewer, "Synthetic adoption restriction reviewed.")
    outcome = erase(privileged_reset, app.public_ref)
    assert outcome.status == "erased"
    assert "historical_agreement_review" in outcome.retained
    remaining = owner_scan(owner, *markers)
    assert {key.split(":")[0] for key in remaining} == {
        "applications_memberagreementonfile"
    }
    assert MemberAgreementOnFile.objects.filter(email_key=ZEPH[1]).exists()
    tombstone = ApplicationEvent.objects.get(application=app, kind=adoption.EVENT)
    assert tombstone.data == {}

    # The old optional NDA had no import row. A later snapshot supplying a UA
    # capture under that identifier cannot prove the envelope was unclaimed.
    old_nda = zeph()["nda_envelope_id"]
    v1.insert(
        "ua_details_capture",
        envelope_id=old_nda,
        outcome="written",
        completed_at=v1.at(20),
        first_seen_at=v1.at(20),
        updated_at=v1.at(20),
    )
    manage_as_owner("catalyst_import_v1", "--source-dsn", v1.dsn, "--run-by", RECORDER)
    later_capture = ImportedRecord.objects.get(
        v1_table="ua_details_capture", data__envelope_id=old_nda
    )
    assert later_capture.imported_at >= tombstone.occurred_at

    known_replays = [
        zeph(),
        entry(*QUILL, envelope=OUTSIDE[0]),
        entry(
            *QUILL,
            envelope=OUTSIDE[1],
            nda_envelope_id=OUTSIDE[0],
            nda_version="nda-v1",
        ),
    ]
    uncertain = [
        entry(*QUILL, envelope=old_nda),
        entry(
            *QUILL, envelope=OUTSIDE[1], nda_envelope_id=old_nda, nda_version="nda-v1"
        ),
    ]
    unrelated = entry(*QUILL, envelope=OUTSIDE[1])
    before = (
        Application.objects.count(),
        PendingAction.objects.count(),
        OutboundMessage.objects.count(),
    )
    result, report = adopt(write(tmp_path, known_replays + uncertain + [unrelated]))
    assert result.returncode == 1 and report["created"] == {}
    assert report["refusals"] == {
        "historical_envelope_already_adopted": len(known_replays),
        "onboarding_history_unverified": len(uncertain),
        "nda_is_a_user_agreement": 1,
    }
    assert (
        Application.objects.count(),
        PendingAction.objects.count(),
        OutboundMessage.objects.count(),
    ) == before

    protected = tmp_path / "isolated-owner-receipts"
    protected.mkdir(mode=0o700)
    for candidate in known_replays + [unrelated]:
        publish_synthetic_receipt(
            protected, candidate, missing_claims=1, last_missing_claim=tombstone.pk
        )

    # Independent assertions cannot override the retained local UA claim in
    # either role. Only an affirmative receipt for the unrelated input clears it.
    result, report = adopt(
        write(tmp_path, known_replays + [unrelated]), receipt_directory=protected
    )
    assert result.returncode == 1 and report["counts"] == {
        "adopted": 1,
        "unchanged": 0,
        "refused": 3,
    }
    assert report["refusals"] == {"historical_envelope_already_adopted": 3}
    assert report["entries"][-1]["outcome"] == "adopted"
    app.refresh_from_db()
    assert app.email_key == f"erased:{app.public_ref}"
    assert not Application.objects.filter(email_key=ZEPH[1]).exists()
    assert (
        Application.objects.count(),
        PendingAction.objects.count(),
        OutboundMessage.objects.count(),
    ) == (
        before[0] + 1,
        before[1],
        before[2],
    )


def existing_case(stage="active", verified=True):
    from django.utils import timezone

    from applications.models import VersionAdoption
    from tests.test_data_model import challenge, version

    app = Application.objects.create(
        email=ZEPH[1],
        email_key=ZEPH[1],
        display_name=ZEPH[0],
        stage=stage,
        contact_verified_at=timezone.now() if verified else None,
    )
    if verified:
        VersionAdoption.objects.create(
            application=app,
            submission_version=version(app),
            via_challenge=challenge(app, used_at=timezone.now()),
        )
    return app


@pytest.mark.parametrize("existing", [True, False])
def test_owner_discovery_seven_publishers_and_one_silent_attachment(
    snapshot, tmp_path, publisher_estate, existing
):
    from config.onboarding_outcomes import with_origin

    app = existing_case() if existing else None
    if app:
        prior = with_origin(Application.objects.all()).get(pk=app.pk).onboarding_origin
        identity = app.stage, app.contact_verified_at, app.email_key, app.display_name
    candidate = zeph(**({"application_ref": str(app.public_ref)} if app else {}))
    path = write(tmp_path, [candidate])
    estate = publisher_estate

    def counts():
        return (
            Application.objects.count(),
            MemberAgreementOnFile.objects.count(),
            AddressReservation.objects.count(),
            ProvisioningRequest.objects.count(),
            ApplicationEvent.objects.count(),
            AutomationPause.objects.count(),
            PendingAction.objects.count(),
            OutboundMessage.objects.count(),
            AgreementInstance.objects.count(),
        )

    before = counts()
    result, batch = adopt(path, "--discover")
    assert result.returncode == 0, result.stderr
    assert_private(result, ZEPH[0], ZEPH[1], OUTSIDE[0])
    assert len(batch["requests"]) == 1
    result, refused = adopt(path, receipt_directory=estate.ready)
    assert refused["refusals"] == {"onboarding_history_unverified": 1}
    adoption_estate(estate, batch)
    result, dry = adopt(path, "--dry-run", receipt_directory=estate.ready)
    assert result.returncode == 0, result.stderr
    assert dry["dry_run"] and counts() == before
    result, report = adopt(path, receipt_directory=estate.ready)
    assert result.returncode == 0 and not report["dry_run"]
    assert report["created"] == dry["created"]
    assert report["entries"][0]["outcome"] == ("linked" if app else "adopted")
    after = counts()
    assert [a - b for a, b in zip(after, before, strict=True)] == [
        int(not existing),
        1,
        1,
        1,
        1,
        int(not existing),
        0,
        0,
        0,
    ]
    target = Application.objects.get(email_key=ZEPH[1])
    event = target.events.get(kind=adoption.EVENT)
    assert event.data["scope_sha256"] == batch["requests"][0]["scope"]
    assert event.data["existing_case"] is existing
    if app:
        assert target.pk == app.pk
        assert (
            target.stage,
            target.contact_verified_at,
            target.email_key,
            target.display_name,
        ) == identity
        assert (
            with_origin(Application.objects.all()).get(pk=target.pk).onboarding_origin
            == prior
        )
        check_attached_mailbox_review(target, event.data["scope_sha256"])
    else:
        assert not target.contact_verified_at
    (estate.ready / (event.data["scope_sha256"] + ".json")).unlink()
    result, rerun = adopt(path, receipt_directory=estate.ready)
    assert rerun["counts"]["unchanged"] == 1 and counts() == after
    result, refusal = adopt(
        write(tmp_path, [entry(*QUILL)]), receipt_directory=estate.ready
    )
    assert refusal["refusals"] == {"envelope_already_adopted": 1} and counts() == after


def check_attached_mailbox_review(target, scope):
    from correspondence import distribution
    from provisioning import closure
    from tests.test_distribution import audience_group, bind
    from workflow.onboarding_receipts import digest

    box = target.reservations.get()
    request = box.requests.get()
    assert not closure.proven_ours(request) and not request.evidence.exists()
    group = audience_group([(target, box, request)])
    ref = group.cases[0]
    review = group.evidence["reviews"][ref]

    def evaluate():
        return distribution.evaluate(group.plan, bind(group.evidence), group.now)

    # Neither a checklist nor an unrelated independent review qualifies.
    for attachment in (None, digest("different adoption")):
        if attachment:
            review["attachment"] = attachment
        summary, selected = evaluate()
        assert summary["hold"] and not selected
        assert summary["reasons"] == {"ownership_unresolved": 1}
    review["attachment"] = scope
    summary, selected = evaluate()
    assert not summary["hold"] and selected[ref]["request"] == str(request.public_id)
    review["permission"] = "denied"
    summary, selected = evaluate()
    assert (
        summary["hold"] and not selected and summary["reasons"] == {"no_permission": 1}
    )
    assert not closure.proven_ours(request) and not request.evidence.exists()


def test_case_reference_is_never_an_identity_override_or_a_fallback(snapshot, tmp_path):
    from uuid import uuid4

    app = existing_case()
    target = str(app.public_ref)
    entries = [
        zeph(application_ref=None),
        zeph(application_ref=str(uuid4())),
        zeph(application_ref=target, email=QUILL[1]),
        zeph(application_ref=target, display_name=QUILL[0]),
        zeph(),
        zeph(email=QUILL[1]),
    ]
    result, report = adopt(write(tmp_path, entries))
    assert result.returncode == 1
    assert report["refusals"] == {
        "application_ref_malformed": 1,
        "case_identity_mismatch": 3,
        "address_known_to_v2": 1,
        "name_matches_existing_case_needs_review": 1,
    }
    assert report["created"] == {}
    assert not Application.objects.filter(email_key=QUILL[1]).exists()


def test_an_nda_needs_its_own_instrument_before_discovery_or_attachment(
    snapshot, tmp_path
):
    for candidate, reason in (
        (zeph(nda_envelope_id=""), "missing_nda_envelope_id"),
        (zeph(nda_envelope_id=OUTSIDE[1]), "nda_is_a_user_agreement"),
    ):
        result, report = adopt(write(tmp_path, [candidate]))
        assert result.returncode == 1 and report["refusals"] == {reason: 1}
        assert report["created"] == {}


def test_unverified_inactive_withdrawn_and_paused_cases_cannot_be_linked(
    snapshot, tmp_path
):
    from django.utils import timezone

    app = existing_case(verified=False)
    path = write(tmp_path, [zeph(application_ref=str(app.public_ref))])

    def protected():
        result, report = adopt(path)
        assert report["refusals"] == {"case_protected": 1} and not report["created"], (
            result.stderr
        )

    protected()
    for stage in ["withdrawn", "closed", "submitted", "active"]:
        Application.objects.filter(pk=app.pk).update(
            stage=stage, contact_verified_at=timezone.now()
        )
        if stage == "active":
            AutomationPause.objects.create(
                subject_type="application",
                subject_id=app.public_ref,
                reason="hold",
                actor_ref="review",
            )
        protected()
    assert not app.events.filter(kind=adoption.EVENT).exists()


def test_owned_mailbox_and_prior_agreement_are_preserved_when_linking(
    snapshot, tmp_path, publisher_estate
):
    from django.utils import timezone
    from workflow.onboarding_receipts import digest

    app = existing_case()
    manage_as_owner(
        "catalyst_member_on_file",
        app.email,
        "--nda",
        "nda-v1.1",
        "--completion-verified",
        "--recorded-by",
        RECORDER,
    )
    prior = MemberAgreementOnFile.objects.get(email_key=app.email_key)
    mailbox = AddressReservation.objects.create(
        application=app,
        local_part=ZEPH[2],
        domain=DOMAIN,
        basis="reviewed_exception",
        reviewed_by="synthetic",
    )
    request = ProvisioningRequest.objects.create(
        application=app,
        reservation=mailbox,
        method="checklist",
        quota_mb=100,
        send_limit=5,
        prerequisite_digest=digest("original"),
        approval_digest=digest("approval"),
        approved_by="synthetic",
        approved_at=timezone.now(),
        status="active",
    )
    path = write(
        tmp_path,
        [entry(application_ref=str(app.public_ref), mailbox_local_part=ZEPH[2])],
    )
    from provisioning.models import ProvisioningEvidence

    # Reservation and a bare account read cannot stand in for an ownership decision.
    ProvisioningEvidence.objects.create(
        request=request,
        kind="adapter_read",
        actor_ref="synthetic",
        facts={
            "local_part": mailbox.local_part,
            "domain": mailbox.domain,
            "suspended": False,
        },
    )
    result, report = adopt(path)
    assert report["refusals"] == {"mailbox_ownership_uncertain": 1}
    ProvisioningEvidence.objects.create(
        request=request,
        kind="staff_confirmed",
        actor_ref="synthetic",
        facts={"decision": "ours"},
    )

    def original_observation(suspended):
        ProvisioningEvidence.objects.create(
            request=request,
            kind="staff_confirmed",
            actor_ref="synthetic",
            facts={
                "decision": "ours",
                "source": "first_generation",
                "local_part": mailbox.local_part,
                "domain": mailbox.domain,
                "suspended": suspended,
            },
        )

    original_observation(True)
    result, report = adopt(path)
    assert report["refusals"] == {"mailbox_ownership_uncertain": 1}
    original_observation(False)
    result, batch = adopt(path, "--discover")
    assert (
        result.returncode == 0
        and batch["requests"][0]["subject"]["reservation"] == "owned"
    ), result.stderr
    adoption_estate(publisher_estate, batch)
    result, report = adopt(path, receipt_directory=publisher_estate.ready)
    assert result.returncode == 0 and report["counts"]["linked"] == 1, result.stderr
    assert report["created"] == {
        "applications.ApplicationEvent": 1,
        "applications.MemberAgreementOnFile": 1,
    }
    prior.refresh_from_db()
    assert prior.superseded_at and prior.covers == {"nda": "nda-v1.1"}
    assert (
        app.reservations.get().pk == mailbox.pk
        and app.provisioning_requests.get().pk == request.pk
    )
    assert app.provisioning_requests.get().approval_digest == digest("approval")
    assert adoption.members.covers(app) == {
        "nda": "nda-v1.1",
        "user_agreement": "ua-v2.4",
    }
    assert not PendingAction.objects.exists()


def test_protected_state_after_discovery_refuses_the_stale_obligation(
    snapshot, tmp_path, publisher_estate
):
    app = existing_case()
    path = write(tmp_path, [zeph(application_ref=str(app.public_ref))])
    _, batch = adopt(path, "--discover")
    adoption_estate(publisher_estate, batch)
    ApplicationEvent.objects.bulk_create(
        [
            ApplicationEvent(
                application=app,
                kind="history_changed",
                actor_type="system",
                actor_ref="test",
            )
        ]
    )
    result, report = adopt(path, receipt_directory=publisher_estate.ready)
    assert result.returncode == 1 and report["refusals"] == {
        "onboarding_history_unverified": 1
    }
    assert (
        not PendingAction.objects.exists()
        and not app.events.filter(kind=adoption.EVENT).exists()
    )


@pytest.mark.parametrize("recovery", [False, True])
def test_a_historical_instrument_cannot_be_assigned_to_a_native_issuer(
    g, monkeypatch, recovery
):
    from agreements import handlers, services
    from correspondence.models import StaffItem
    from tests.test_agreements import admitted, approve, activate, nda, run_worker

    app = admitted(g, monkeypatch)
    approve(g)
    activate()
    prior = Application.objects.create(
        email="prior@example.invalid",
        email_key="prior@example.invalid",
        display_name="Prior member",
        stage="active",
    )
    envelope = "envelope_0001"
    ApplicationEvent.objects.bulk_create(
        [
            ApplicationEvent(
                application=prior,
                kind="adopted_existing_member",
                actor_type="system",
                actor_ref="test",
                data={
                    "ua_envelope_id": envelope,
                    "nda_envelope_id": "",
                    "ua_record": 1,
                },
            )
        ]
    )
    # The fake issues envelope_0001. The provider may return it immediately or
    # lose the reply and supply it on a subsequent search.
    if recovery:
        g.fake.fault("POST /envelope/use", ("drop_after",))
    run_worker()
    assert len(g.fake.calls("POST", "/envelope/use")) == 1
    instance = nda(app)
    assert not instance.envelope_id and instance.issue_status == "create_uncertain"
    assert StaffItem.objects.filter(
        application=app, reason_code=handlers.DUPLICATE_ENVELOPES
    ).exists()
    with pytest.raises(services.Refused, match="duplicate_envelopes_open"):
        services.decide_uncertain_create(instance.pk, g.agreement_decider, "abandon")
    assert not g.fake.calls("POST", "/envelope/distribute")


@pytest.mark.parametrize("claim", ["intake_mailbox", "reserved_contact"])
def test_cross_address_claim_after_discovery_prevents_attachment(
    snapshot, tmp_path, publisher_estate, claim
):
    candidate = zeph()
    path = write(tmp_path, [candidate])
    result, batch = adopt(path, "--discover")
    assert result.returncode == 0
    adoption_estate(publisher_estate, batch)
    other_address = (
        f"{ZEPH[2]}@{DOMAIN}"
        if claim == "intake_mailbox"
        else "someone@example.invalid"
    )
    other = Application.objects.create(
        email=other_address,
        email_key=other_address,
        display_name="Another member",
        stage="active",
    )
    if claim == "reserved_contact":
        local, domain = ZEPH[1].split("@")
        AddressReservation.objects.create(
            application=other,
            local_part=local,
            domain=domain,
            basis="reviewed_exception",
            reviewed_by="synthetic",
        )
    before = (
        Application.objects.count(),
        AddressReservation.objects.count(),
        ApplicationEvent.objects.count(),
    )
    result, report = adopt(path, receipt_directory=publisher_estate.ready)
    assert result.returncode == 1 and report["refusals"] == {"address_known_to_v2": 1}
    assert not report["created"]
    assert before == (
        Application.objects.count(),
        AddressReservation.objects.count(),
        ApplicationEvent.objects.count(),
    )


def test_retained_secondary_alone_prevents_an_unrelated_new_adoption(snapshot):
    from django.db import transaction
    from django.utils import timezone
    from tests.test_repeat_confirmation import retention

    # As in the retention guard tests the placeholder message keys are deferred
    # and rolled back. No corresponding AddressChange exists.
    with transaction.atomic():
        app = Application.objects.get(email_key=CASEY[1])
        at = timezone.now()
        retention(
            application=app,
            other_address=ZEPH[1],
            state="confirmed",
            verified_confirmed_at=at,
            other_confirmed_at=at,
            resolved_at=at,
        )
        assert not app.address_changes.exists()
        with pytest.raises(adoption.Refused, match="address_known_to_v2"):
            adoption.discover(zeph(), DOMAIN)
        transaction.set_rollback(True)
