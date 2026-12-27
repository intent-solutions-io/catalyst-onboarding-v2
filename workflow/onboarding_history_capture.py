"""Historical evidence from the settled import and current provider listings.

The retirement receipt and the digest of the reviewed import inventory are enrolled
together. A fresh batch may reuse that inventory only while the database agrees.
Neither producer can authorize adoption, an invitation or a service reply.
"""

import uuid
from collections import Counter
from pathlib import Path

from agreements.models import AgreementInstance
from applications.identity import email_key
from applications.models import Application, ApplicationEvent, MemberAgreementOnFile
from correspondence.models import AddressChange
from firstgen import mailbox_history, signing_history
from firstgen.models import ImportedCase, ImportedRecord, ImportRun
from firstgen.source import COUNTED, TABLES
from workflow import onboarding_agreements_capture as agreements
from workflow import onboarding_identity_capture as identity
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.onboarding_capture import Derived, Refusal


def subject(request):
    app = (
        Application.objects.filter(public_ref=uuid.UUID(request["case"]))
        .values("id", "email_key")
        .first()
    )
    if not app or "@" not in app["email_key"] or app["email_key"].startswith("erased:"):
        raise Refusal("subject_unknown")
    if receipts.digest([app["email_key"]]) != request["identities"]:
        raise Refusal("identity_mismatch")
    return app


def empty_streams(source):
    return {name: [] for name in sources.ORDER[source]}


def count(value):
    sources.require(type(value) is int and value >= 0)
    return value


def inventory():
    """Compare the final cumulative report with every row, including earlier runs."""
    runs = list(
        ImportRun.objects.order_by("recorded_at", "public_id").values_list(
            "public_id", "source_ref", "recorded_at", "report"
        )
    )
    sources.require(runs and sources.hex_digest(runs[-1][1]))
    final = runs[-1][3]
    sources.require(
        count(final["failures"])
        == count(final["personal_rows_dropped_without_reason"])
        == 0
    )
    tables = final["tables"]
    sources.require(set(tables) == set(TABLES) | set(COUNTED))
    cases = list(
        ImportedCase.objects.order_by("v1_case_id").values_list(
            "v1_case_id", "application_id", "run_ref"
        )
    )
    records = list(
        ImportedRecord.objects.order_by("v1_table", "v1_id").values_list(
            "v1_table", "v1_id", "application_id", "run_ref"
        )
    )
    owners = {app for _, app, _ in cases}
    sources.require(owners and all(key for key, _, _ in cases))
    totals = Counter(row[0] for row in records)
    # The importer also writes derived revisions, counted in created but not in source table totals.
    revisions = {mailbox_history.TABLE, signing_history.TABLE}
    sources.require(set(totals) <= (set(TABLES) - {"onboarding_case"}) | revisions)
    case_ids = {app: key for key, app, _ in cases}
    agreement_owners = {
        key: app for table, key, app, _ in records if table == "agreement"
    }
    for table, key, owner, _ in records:
        if table in revisions:
            original, separator, revision = key.rpartition(":")
            sources.require(
                separator and sources.hex_digest(revision) and owner in owners
            )
            if table == mailbox_history.TABLE:
                sources.require(original == case_ids[owner])
            else:
                sources.require(agreement_owners.get(original) == owner)
    totals["onboarding_case"] = len(cases)
    for name, row in tables.items():
        read = count(row["read"])
        mapped = count(row["mapped"]) + count(row["already_imported"])
        sources.require(count(row["unaccounted"]) == 0)
        if name in COUNTED:
            sources.require(
                mapped == 0 and row["skipped"] == {"operational_not_imported": read}
            )
        else:
            sources.require(row["skipped"] == {} and read == mapped == totals[name])
    jobs = final["jobs"]
    sources.require(
        jobs["open_or_failed_for_cases"] == {} and count(jobs["queued_in_v2"]) == 0
    )
    sources.require(
        sum(count(n) for n in jobs["by_kind_status"].values()) == tables["job"]["read"]
    )
    per_run = Counter(ref for _, _, ref in cases)
    per_record = Counter(ref for _, _, _, ref in records)
    refs = {ref for ref, *_ in runs}
    sources.require((set(per_run) | set(per_record)) <= refs)
    for ref, source, _, report in runs:
        sources.require(source == runs[-1][1])
        created = report["created"]
        sources.require(count(created.get("firstgen.ImportedCase", 0)) == per_run[ref])
        sources.require(
            count(created.get("firstgen.ImportedRecord", 0)) == per_record[ref]
        )
    for table, key, owner, _ in records:
        sources.require(
            key
            and (
                owner in owners
                or owner is None
                and table
                in {
                    "mailbox_cursor",
                    "outbound_message",
                    "inbound_message",
                    "ua_details_capture",
                }
            )
        )
    proof = receipts.digest(
        [
            [
                [str(ref), source, stamp.isoformat(), report]
                for ref, source, stamp, report in runs
            ],
            [[key, owner, str(ref)] for key, owner, ref in cases],
            [[table, key, owner, str(ref)] for table, key, owner, ref in records],
        ]
    )
    return proof, owners, records


class FlaskHistory:
    source = "flask_history"
    dataset = "completed-import-1"
    query_sha256 = receipts.digest(
        [
            dataset,
            sorted(TABLES),
            sorted(COUNTED),
            mailbox_history.TABLE,
            signing_history.TABLE,
        ]
    )

    def check_config(self, config):
        for key in ("retirement_receipt", "inventory_sha256"):
            sources.require(sources.hex_digest(config[key]))
        sources.require(count(config["retired_at"]) > 0)

    def prepare(self, config, now):
        try:
            proof, owners, records = inventory()
            sources.require(
                proof == config["inventory_sha256"] and config["retired_at"] <= now
            )
        except KeyError, TypeError, ValueError:
            raise Refusal("input_untrusted") from None
        return (
            owners,
            records,
            {
                "retirement_receipt": config["retirement_receipt"],
                "through_retirement": config["retired_at"],
                "unattached_coverage": True,
                "inventory_sha256": proof,
            },
        )

    def derive(self, state, request, now):
        owners, records, pin = state
        app = subject(request)
        streams = empty_streams(self.source)
        if app["id"] in owners:
            streams["cases"].append({"state": "imported"})
        for table, _, owner, _ in records:
            if owner is None and table in ("outbound_message", "inbound_message"):
                streams["unattached"].append({"state": "unresolved"})
            elif owner == app["id"]:
                stream = {
                    "case_release": "releases",
                    "mailbox_account": "mailboxes",
                    mailbox_history.TABLE: "mailboxes",
                    "intake_request": "intakes",
                    "intake_revision": "intakes",
                    "outbound_message": "correspondence",
                    "inbound_message": "correspondence",
                    "applicant_message": "correspondence",
                }.get(
                    table,
                    "agreements" if table in agreements.HISTORY_TABLES else "cases",
                )
                streams[stream].append({"state": "imported"})
        return Derived(identities=request["identities"], streams=streams, pin_extra=pin)


class Membership:
    source = "membership"
    dataset = "membership-projection-2"
    query_sha256 = receipts.digest(
        [dataset, agreements.QUERY_SHA256, identity.QUERY_SHA256]
    )

    def check_config(self, config):
        sources.require(sources.hex_digest(config["provider_tenant_sha256"]))
        paths = [
            Path(config[key]).resolve()
            for key in ("mailhost_inputs", "inputs", "pins", "captures")
        ]
        sources.require(
            len(set(paths)) == len(paths)
            and Path(config["mailhost_inputs"]).is_absolute()
        )
        sources.require(
            type(config["mailhost_uid"]) is int and config["mailhost_uid"] > 0
        )
        sources.require(
            config["mailhost_uid"]
            not in (
                config["capture_uid"],
                config["publisher_uid"],
                config["inputs_uid"],
            )
        )

    def prepare(self, config, now):
        listing = agreements._listing(config, now)
        boxes, forwards, until = identity._provider(
            {"inputs": config["mailhost_inputs"], "inputs_uid": config["mailhost_uid"]},
            now,
        )
        listing.update(
            boxes=boxes, forwards=forwards, until=min(until, listing["until"])
        )
        return listing

    def derive(self, state, request, now):
        app = subject(request)
        pk = app["id"]
        keys = {app["email_key"]}
        for address in AddressChange.objects.filter(application_id=pk).values_list(
            "new_address", flat=True
        ):
            keys.add(email_key(address))
        streams = self._claims(state, keys, pk)
        if Application.objects.filter(id=pk, stage="active").exists():
            streams["roster"].append(
                {
                    "case": request["case"],
                    "identities": request["identities"],
                    "state": "activated_by_case",
                }
            )
        return Derived(
            identities=request["identities"],
            streams=streams,
            lives_until=state["until"],
            pin_extra={"tenant": state["tenant"]},
        )

    def for_address(self, state, address):
        """Email-scoped evidence for the owner paths. No case exemption or dispatch clearance."""
        key = email_key(address)
        streams = self._claims(state, {key}, None)
        if (
            Application.objects.filter(email_key=key).exists()
            or AddressChange.objects.filter(new_address__iexact=key).exists()
        ):
            streams["exceptions"].append({"state": "known_case"})
        return {receipts.digest(key): streams}

    def _claims(self, state, keys, pk):
        digests = {receipts.digest(key) for key in keys}
        streams = empty_streams(self.source)
        roster = streams["roster"]
        exceptions = streams["exceptions"]
        adoptions = streams["adoptions"]
        if digests & state["boxes"]:
            roster.append({"state": "current_mailbox"})
        if digests & state["forwards"]:
            exceptions.append({"state": "forwarder"})
        on_file = MemberAgreementOnFile.objects.filter(
            email_key__in=keys, superseded_at__isnull=True
        )
        if (
            on_file.filter(covers__has_key="user_agreement").exists()
            or ApplicationEvent.objects.filter(
                application_id=pk, kind="adopted_existing_member"
            ).exists()
        ):
            adoptions.append({"state": "adopted"})
        elif on_file.exists():
            exceptions.append({"state": "partial_agreement"})
        if (
            pk is not None
            and ImportedRecord.objects.filter(
                application_id=pk,
                v1_table__in=(
                    *agreements.HISTORY_TABLES,
                    "mailbox_account",
                    mailbox_history.TABLE,
                ),
            ).exists()
        ):
            adoptions.append({"state": "historical"})
        history = agreements.AgreementsDeriver._unattached_history(state, digests)
        if "unplaceable" in history:
            exceptions.append({"state": "unplaced"})
        if "historical" in history:
            adoptions.append({"state": "historical"})
        own = {
            receipts.digest(value)
            for value in AgreementInstance.objects.filter(
                application_id=pk, signing_status="signing_complete_verified"
            )
            .exclude(envelope_id="")
            .values_list("envelope_id", flat=True)
        }
        for digest in digests:
            for entry in state["by_address"].get(digest, ()):
                if (
                    entry["status"] == "UNKNOWN"
                    or any(
                        r["role"] == "UNKNOWN" or r["signing"] == "UNKNOWN"
                        for r in entry["recipients"]
                    )
                    or len(state["by_envelope"][entry["envelope"]]) != 1
                    or (
                        entry["status"] != "COMPLETED"
                        and entry["completed_at"] is not None
                    )
                ):
                    exceptions.append({"state": "ambiguous"})
                elif entry["status"] == "COMPLETED":
                    if (
                        not entry["completed_at"]
                        or entry["completed_at"] < entry["created_at"]
                        or not any(
                            r["role"] == "SIGNER"
                            and r["signing"] == "SIGNED"
                            and r["address"] == digest
                            for r in entry["recipients"]
                        )
                    ):
                        exceptions.append({"state": "ambiguous"})
                    elif entry["envelope"] not in own:
                        roster.append({"state": "prior_signature"})
        return streams
