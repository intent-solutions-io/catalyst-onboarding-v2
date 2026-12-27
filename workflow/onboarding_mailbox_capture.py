"""Read-only mailbox evidence. An unproved claim is a hold, a broken listing a fault."""

import uuid

from django.db import connection
from firstgen import mailbox_history
from provisioning import credential_history
from provisioning.models import (
    AddressReservation,
    CredentialSetup,
    ProvisioningRequest,
    ProvisioningAttempt,
    ProvisioningEvidence,
)
from workflow import onboarding_identity_capture as identity
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.onboarding_capture import Derived, Refusal, read_input
from workflow.onboarding_digests import address_digest
from workflow.onboarding_history_capture import empty_streams, subject
from workflow.onboarding_mailhost_supplier import MAILBOX_FILE


class Mailbox:
    source = "mailbox"
    dataset = "mailbox-projection-1"
    query_sha256 = receipts.digest([dataset, identity.QUERY_SHA256])

    def check_config(self, config):
        sources.require(sources.hex_digest(config["domain_sha256"]))

    def prepare(self, config, now):
        listing = read_input(config, identity.PROVIDER_FILE)
        boxes, forwards, until = identity.validate_listing(listing, config, now)
        extra = read_input(config, MAILBOX_FILE)
        try:
            sources.require(
                isinstance(extra, dict)
                and set(extra)
                == {
                    "version",
                    "domain",
                    "listing",
                    "suspended",
                    "disputed",
                    "destinations",
                    "unusual",
                }
                and type(extra["version"]) is int
                and extra["version"] == 1
                and extra["listing"] == receipts.digest(listing)
                and extra["domain"] == config["domain_sha256"]
                and type(extra["unusual"]) is int
                and extra["unusual"] >= 0
            )
            suspended, disputed, destinations = (
                set(identity._hex_list(extra[key]))
                for key in ("suspended", "disputed", "destinations")
            )
            sources.require((suspended | disputed) <= boxes)
        except ValueError:
            raise Refusal("input_malformed") from None
        return {
            "domain": extra["domain"],
            "boxes": boxes,
            "aliases": forwards | destinations,
            "blocked": suspended | disputed,
            "until": until,
        }

    def derive(self, state, request, now):
        app = subject(request)
        streams = empty_streams(self.source)
        self._project(state, request, app, streams)
        return Derived(
            identities=request["identities"],
            streams=streams,
            lives_until=state["until"],
            pin_extra={"domain": state["domain"]},
        )

    def _project(self, state, request, app, streams):
        pk = app["id"]
        effect = request["effect"]
        cases = ProvisioningRequest.objects.filter(application_id=pk)
        reservations = AddressReservation.objects.filter(application_id=pk)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT kind, data::text, actor_ref FROM public.catalyst_mailbox_events WHERE application_id = %s",
                [pk],
            )
            events = [
                (kind, sources._json(data), actor)
                for kind, data, actor in cursor.fetchall()
            ]
            cursor.execute(
                "SELECT application_id, digest, local_part, domain, valid FROM public.catalyst_mailbox_history"
            )
            historical = cursor.fetchall()
        if any(valid is not True for _, _, _, _, valid in historical):
            raise Refusal("input_malformed")
        deliveries = [
            (kind, data) for kind, data, _ in events if kind != "provisioning_verified"
        ]
        private = address_digest(app["email_key"])
        if private in state["aliases"] or private in state["boxes"]:
            streams["aliases"].append({"state": "existing_address"})
        if any(owner == pk for owner, *_ in historical):
            streams["accounts"].append({"state": "imported"})
        if effect not in sources.MAILBOX_CONTINUATION | sources.CREDENTIALS:
            if reservations.exists() or cases.exists():
                streams["reservations"].append({"state": "prior_request"})
            if deliveries:
                streams["prior_credentials"].append({"state": "prior_delivery"})
            return

        row = (
            cases.filter(public_id=uuid.UUID(request["provisioning"]))
            .values(
                "id",
                "reservation_id",
                "status",
                "method",
                "quota_mb",
                "send_limit",
                "stop_requested_at",
                "superseded_by_id",
            )
            .first()
        )
        if not row or cases.exclude(id=row["id"]).exists():
            return
        reservation = (
            reservations.filter(id=row["reservation_id"], released_at__isnull=True)
            .values("local_part", "domain")
            .first()
        )
        if not reservation or reservations.exclude(id=row["reservation_id"]).exists():
            return
        local, domain = reservation["local_part"], reservation["domain"]
        mailbox = address_digest(f"{local}@{domain}")
        if (
            mailbox != request["mailbox"]
            or receipts.digest(domain.lower()) != state["domain"]
            or row["method"] != "api"
            or row["stop_requested_at"]
            or row["superseded_by_id"]
            or AddressReservation.objects.filter(
                local_part__iexact=local, domain__iexact=domain
            )
            .exclude(id=row["reservation_id"])
            .exists()
        ):
            return
        binding = {
            "case": request["case"],
            "request": request["provisioning"],
            "mailbox": mailbox,
        }
        streams["reservations"].append({**binding, "state": "reserved"})
        if mailbox in state["aliases"]:
            streams["aliases"].append({"state": "forwarding"})
        if mailbox in state["blocked"] or self._imported_address(
            historical, local, domain
        ):
            streams["accounts"].append({"state": "disputed"})
        attempts = list(
            ProvisioningAttempt.objects.filter(request_id=row["id"]).values_list(
                "step", "outcome", "absent_before", "finished_at"
            )
        )
        evidence = list(
            ProvisioningEvidence.objects.filter(request_id=row["id"]).values_list(
                "kind", "facts", "actor_ref"
            )
        )
        setups = list(
            CredentialSetup.objects.filter(request_id=row["id"]).values(
                "public_id",
                "series",
                "state",
                "recipient",
                "completed_at",
                "set_attempts",
                "revealed_at",
                "mode",
            )
        )
        if effect == sources.CREATE:
            if mailbox in state["boxes"]:
                streams["accounts"].append({"state": "already_exists"})
            if (
                row["status"] not in ("approved", "awaiting_approval")
                or attempts
                or evidence
                or setups
                or events
            ):
                streams["creation"].append({"state": "previous_activity"})
            return
        expected_status = {
            sources.ACTIVATE: "setup_complete",
            sources.WELCOME: "active",
        }.get(effect, "setup_pending")
        if row["status"] != expected_status:
            return
        if mailbox in state["boxes"]:
            streams["accounts"].append({**binding, "state": "owned"})
        if (
            len(attempts) == 1
            and attempts[0][:3] == ("create", "succeeded", True)
            and attempts[0][3]
        ):
            streams["creation"].append(
                {**binding, "state": "created_after_verified_absence"}
            )
        facts = {
            **reservation,
            "quota_mb": row["quota_mb"],
            "send_limit": row["send_limit"],
            "suspended": False,
        }
        verifications = [
            (data, actor)
            for kind, data, actor in events
            if kind == "provisioning_verified"
        ]
        if (
            len(evidence) == 1
            and evidence[0][0] == "adapter_read"
            and receipts.digest(evidence[0][1]) == receipts.digest(facts)
            and evidence[0][2].startswith("pending_action:")
            and verifications
            == [({"request": binding["request"], "by": "api"}, evidence[0][2])]
        ):
            streams["verification"].append(
                {**binding, "state": "provider_read_verified"}
            )
        self._credentials(request, app, setups, deliveries, binding, streams)

    @staticmethod
    def _imported_address(historical, local, domain):
        digest = mailbox_history.address_digest(local, domain)
        for _, old_digest, old_local, old_domain, _ in historical:
            if old_local is not None:
                if not old_local or not old_domain:
                    raise Refusal("input_malformed")
                old_digest = mailbox_history.address_digest(old_local, old_domain)
            if old_digest == digest:
                return True
        return False

    @staticmethod
    def _credentials(request, app, setups, events, binding, streams):
        records = streams["prior_credentials"]
        if len(setups) != 1:
            records.append({"state": "unresolved"})
            return
        setup = setups[0]
        if setup["series"] != 0 or address_digest(setup["recipient"]) != address_digest(
            app["email_key"]
        ):
            records.append({"state": "unresolved"})
            return
        if request["effect"] in sources.CREDENTIALS:
            invite = setup["mode"] == CredentialSetup.Mode.SET_YOUR_OWN
            if (
                invite != (request["effect"] == "provision_invite")
                or events
                or setup["state"] != "invitation_pending"
                or setup["completed_at"]
                or setup["set_attempts"]
                or setup["revealed_at"]
                or str(setup["public_id"]) != request["input"]
            ):
                records.append({"state": "prior_delivery"})
            return
        if setup["state"] != "completed" or not setup["completed_at"]:
            return
        mode = setup["mode"]
        expected = {
            CredentialSetup.Mode.SET_YOUR_OWN: {
                credential_history.INVITED,
                credential_history.COMPLETED,
            },
            CredentialSetup.Mode.ONE_TIME_PASSWORD: {credential_history.SENT},
            CredentialSetup.Mode.ONE_TIME_LINK: {
                credential_history.SENT,
                "provisioning_password_revealed",
            },
        }.get(mode)
        if (
            not expected
            or len(events) != len(expected)
            or {kind for kind, _ in events} != expected
        ):
            return
        if (mode == CredentialSetup.Mode.ONE_TIME_LINK) != bool(setup["revealed_at"]):
            return
        for kind, data in events:
            if not isinstance(data, dict) or data.get("request") != binding["request"]:
                return
            if kind != credential_history.COMPLETED or "series" in data:
                if not credential_history.about(data, binding["request"], 0):
                    return
            if kind == credential_history.SENT:
                expected_delivery = {"request": binding["request"], "series": 0}
                if mode == CredentialSetup.Mode.ONE_TIME_LINK:
                    expected_delivery.update(delivery="link", armed=True)
                if receipts.digest(data) != receipts.digest(expected_delivery):
                    return
        records.append(
            {
                **binding,
                "setup": str(setup["public_id"]),
                "series": 0,
                "state": "delivered",
            }
        )
