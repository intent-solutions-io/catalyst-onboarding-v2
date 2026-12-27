#!/usr/bin/env python3
"""Synthetic rehearsal of the guarded production rollout (bead dy7.16.1). Standard library only.

It builds an isolated, synthetic host in a temporary directory: the REAL `deploy/production/guarded-rollout.sh`, the
REAL `deploy/production/check-rollout` and the real staging adapter library, driven against stand-ins for `docker`
(Compose), `df`, the estate deploy wrapper, the pre-deploy backup/migration and the release's apply and smoke programs.
The stand-ins answer from fixture JSON shaped exactly like the target image's `catalyst_release readback` output, so
each fault is one changed fact. Nothing here contacts a daemon, a provider or a host.

    python3 scripts/rollout_rehearsal.py             # every fault and the positive control; exit 1 on any miss
    python3 scripts/rollout_rehearsal.py --fault in_flight_action

`scripts/rollout_drill.sh` runs this behind the dev-box-only guards; tests/test_or04_rollout.py imports it.

For every fault the rollout must stop, leave the estate HOLD and the durable pending record (deploy id, commit, target)
in place, never ask the previous image to start (`apply:<previous>`), never write the release receipt, and refuse a
second run until a person reconciles. A fault refused by the release manifest stops earlier: before the pending record,
the fence and any stand-in call at all.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TARGET = "sha256:" + "a" * 64
PREVIOUS = "sha256:" + "b" * 64
OTHER = "sha256:" + "d" * 64
REVISION = "c" * 40
DB_IMAGE = "postgres:16.15@sha256:" + "e" * 64
PROXY_IMAGE = "caddy:2.10.2-alpine@sha256:" + "f" * 64
OTHER_SERVICES = f"db {DB_IMAGE}\nproxy {PROXY_IMAGE}\n"
DEPLOY_ID = "test-release"
PUBLICATION = "/run/catalyst/onboarding-reconciliation"
RELEASE_INPUTS = (
    "check-rollout",
    "apply.sh",
    "smoke.sh",
    "deploy-wrapper.sh",
    "rollout-evidence.json",
)
ADAPTER_INPUTS = (
    "lib.sh",
    "stack.sh",
    "predeploy.sh",
    "capture.sh",
    "receipt.sh",
    "smoke.sh",
    "health_receipts.py",
)
CONFIG_INPUTS = (
    "__init__.py",
    "release.py",
    "personal_data" + "_scan.py",
)  # the reviewed code the adapters run
UNCERTAIN_SOURCES = (
    "ledger",
    "envelope_attempt",
    "provisioning_attempt",
    "outbound_message",
    "credential_setup",
    "journal",
)
# The tables whose rows are effect evidence (the fenced baseline holds their highest ids) and what serving reports.
EVIDENCE_MAX_IDS = {
    "outbound_message": 40,
    "envelope_attempt": 30,
    "countersign_claim": 2,
    "provisioning_attempt": 20,
    "credential_setup": 10,
}
EVIDENCE_SOURCES = (*EVIDENCE_MAX_IDS, "ledger_in_flight", "ledger_running_live")
ROLES = (
    "owner",
    "app",
    "retention",
    "backup",
    "fetcher",
    "source",
    "capture_identity",
    "capture_correspondence",
    "capture_agreements",
    "capture_flask_history",
    "capture_membership",
    "capture_mailbox",
)
CONTRACT = (
    "app_not_owner_member", "app_not_retention_member", "app_no_schema_create", "retention_reads_review_facts",
    "app_cannot_read_review_facts", "retention_cannot_update_review_facts", "app_reads_erasure_scope",
    "app_cannot_write_erasure_scope", "retention_cannot_write_erasure_decision",
)  # fmt: skip

FAKE_DOCKER = r'''#!/usr/bin/env python3
"""Stand-in docker: answers every call the rollout makes from fixture files under $ROLLOUT_HOST."""
import json, os, sys
from pathlib import Path

host = Path(os.environ["ROLLOUT_HOST"])
fault = os.environ.get("FAULT", "none")
args = sys.argv[1:]
with open(host / "calls", "a") as calls:
    calls.write(" ".join(args) + "\n")


def events(name):
    with open(os.environ["EVENTS"], "a") as out:
        out.write(name + "\n")


def show(name, default=""):
    path = host / name
    sys.stdout.write(path.read_text() if path.exists() else default)


if args[0] == "image":
    if "Labels" in " ".join(args):
        print("wrong" if fault == "wrong_image" else os.environ["CATALYST_EXPECTED_COMMIT"])
    else:
        show("image_ids")
elif args[0] == "run":  # in_image: docker run --rm --network none --entrypoint python IMAGE -m config.release <what>
    what = args[args.index("config.release") + 1]
    if what == "known":
        print(json.dumps(["demo.first", "demo.second"]))
    elif what == "forward-only":
        print("[]")
    elif what == "blockers":
        show("blockers")
        print()
    else:
        sys.exit(72)
elif args[0] == "ps":  # docker ps --filter network=<project>_<name> --format ...
    wanted = [a.split("=", 1)[1] for a in args if a.startswith("network=")][0].rsplit("_", 1)[1]
    show("net-" + wanted)
elif args[0] == "compose":
    rest = args[args.index("-f") + 2:]
    running = host / "running"
    if rest[0] == "stop":
        events("stop")
        # Only what is named stops; the database and the proxy keep running, as on the real stack.
        stopped = [a for a in rest[1:] if not a.startswith("-") and not a.isdigit()]
        running.write_text("".join(l + "\n" for l in running.read_text().splitlines() if l.split()[0] not in stopped))
        baseline = Path(os.environ["DW_STATE_DIR"]) / "rollout-baseline.json"
        if fault == "baseline_lost" and baseline.exists():
            baseline.unlink()
        if fault == "baseline_other_release" and baseline.exists():
            baseline.write_text(json.dumps({"identity": ["another", "release", "x"]}))
    elif rest[0] == "ps":
        lines = [line.split() for line in running.read_text().splitlines()]
        if "--format" in rest and "{{.Health}}" in rest[rest.index("--format") + 1]:
            # Compose prints a health state only for services that define a health check (egress); others print none.
            egress_health = (host / "egress-health").read_text().strip() if (host / "egress-health").exists() else "healthy"
            sys.stdout.write("".join(f"{s} {egress_health if s == 'egress' else ''}\n" for s, _ in lines))
        elif "--format" in rest:
            sys.stdout.write("".join(f"{s} {i}\n" for s, i in lines))
        else:
            named = rest[rest.index("--services") + 1:]
            sys.stdout.write("".join(f"{s}\n" for s, _ in lines if s in named))
    elif rest[0] == "config":
        volumes = json.loads((host / "volumes.json").read_text())
        image = (host / "config_image").read_text().strip() if (host / "config_image").exists() else os.environ["CATALYST_IMAGE"]
        print(json.dumps({"services": {n: {"image": image, "volumes": volumes.get(n, [])} for n in ("web", "worker", "fetcher", "egress", "db")}}))
    elif rest[0] == "run" and rest[-2:] == ["python", "-"]:
        sys.stdin.read()
        sys.exit(14 if fault == "grant_failure" else 0)
    elif rest[0] in ("run", "exec") and "catalyst_release" in rest:
        what = rest[rest.index("catalyst_release") + 1]
        if rest[0] == "exec" and not any(l.startswith("worker ") for l in running.read_text().splitlines()):
            sys.exit(1)
        if what == "applied":
            print(json.dumps(["demo.first"] if fault == "unexpected_schema" else ["demo.first", "demo.second"]))
        elif what == "receipt":
            show("receipt.json")
        elif what == "readback":
            section = rest[rest.index("readback") + 1]
            served = host / f"readback-{section}.serving.json"
            before = host / f"readback-{section}.preflight.json"  # what the database says before the first migration
            migrated = "predeploy" in Path(os.environ["EVENTS"]).read_text().split()
            if rest[0] == "exec" and served.exists():
                show(served.name)
            else:
                show(before.name if before.exists() and not migrated else f"readback-{section}.json")
        else:
            sys.exit(73)
    else:
        sys.exit(70)
else:
    sys.exit(71)
'''


def _script(path, content, interpreter="bash"):
    header = (
        "#!/usr/bin/env bash\nset -eu\n"
        if interpreter == "bash"
        else f"#!/usr/bin/env {interpreter}\n"
    )
    path.write_text(header + content + "\n")
    path.chmod(0o750)


def host_base():
    """The directory a rehearsal host is built in. The guard requires every input and every parent up to the top of its
    chain to belong to the running owner and be closed to group and others. An unprivileged user cannot own anything the
    guard accepts, so the seam ends the chain at the host itself, and the host sits under /tmp (the only place the seam
    accepts). Root has no seam: the production rule applies unchanged, and /tmp (sticky, writable by everyone) can never
    be part of a protected chain, so root's host sits under /run, which belongs to root. The result is the same whatever
    the checkout's owner or umask: every input is copied into the host with modes the harness sets."""
    return Path("/run") if os.geteuid() == 0 else Path("/tmp")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _now():
    return datetime.now(timezone.utc)


def _stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Fault:
    reaches: (
        str  # preflight | fenced | migrate | before-start | apply | serving | manifest
    )
    code: (
        str | None
    )  # the refusal code the program must print, None when a stand-in step fails instead
    mutate: object = (
        None  # a function of the World, applied before the manifest is sealed
    )
    tamper: object = (
        None  # a function of the World, applied after the manifest is sealed
    )


class Result:
    def __init__(self, completed, events):
        self.returncode, self.stdout, self.stderr, self.events = (
            completed.returncode,
            completed.stdout,
            completed.stderr,
            events,
        )


class World:
    def __init__(self, root):
        self.root = Path(root)
        self.production = self.root / "deploy" / "production"
        self.adapters = self.root / "deploy" / "staging" / "adapters"
        self.reviewed_readback = self.production / "check-rollout"
        self.state = self.root / "state"
        self.wrapper = self.state / "wrapper"
        self.release = self.root / "release"
        self.tools = self.root / "bin"
        self.host = self.root / "host"
        for path in (self.production, self.adapters, self.wrapper, self.release, self.tools, self.host,
                     self.root / "storage", self.root / "backups", self.root / "drills"):  # fmt: skip
            path.mkdir(parents=True)
        self.config = self.root / "config"
        self.config.mkdir()
        self.events = self.state / "events"
        source = REPO / "deploy"
        for name in ("guarded-rollout.sh", "check-rollout"):
            shutil.copy2(source / "production" / name, self.production / name)
        for name in (
            "lib.sh",
            "stack.sh",
            "capture.sh",
            "smoke.sh",
            "health_receipts.py",
        ):
            shutil.copy2(source / "staging" / "adapters" / name, self.adapters / name)
        for name in (
            CONFIG_INPUTS
        ):  # the reviewed code the adapters run (python3 -m config.release)
            shutil.copy2(REPO / "config" / name, self.config / name)
        (self.state / "current-image").write_text(PREVIOUS)
        (self.state / "forward-only.json").write_text("[]")
        self.events.touch()
        self.compose_file = self.root / "fixture.yaml"
        self.compose_file.write_text('{"name": "isolated-rollout"}\n')
        self._shims()
        self._fixtures()
        self.protect()
        self.env = {
            "PATH": str(self.tools) + os.pathsep + os.environ["PATH"],
            "CATALYST_STACK_ENV": "production",
            "CATALYST_COMPOSE_PROJECT": "isolated-rollout",
            "CATALYST_COMPOSE_FILE": str(self.compose_file),
            "CATALYST_EXPECTED_COMMIT": REVISION,
            "CATALYST_PREVIOUS_IMAGE": PREVIOUS,
            "CATALYST_RELEASE_DIR": str(self.release),
            "CATALYST_DEPLOY_STATE": str(self.state),
            "DW_STATE_DIR": str(self.wrapper),
            "CATALYST_DEPLOY_ID": DEPLOY_ID,
            "CATALYST_RELEASE_LOCK": str(self.root / "release.lock"),
            "CATALYST_BACKUP_RECEIPTS": str(self.root / "backups"),
            "CATALYST_DRILL_RECEIPTS": str(self.root / "drills"),
            "ROLLOUT_HOST": str(self.host),
            "EVENTS": str(self.events),
            # The one seam: the guard demands root-owned inputs, and an unprivileged user cannot make any. It accepts the
            # invoking user's own only for a host like this one (under /tmp, named rollout-rehearsal-*), never otherwise.
            "CATALYST_ROLLOUT_REHEARSAL": str(os.geteuid()),
        }
        if (
            os.geteuid() == 0
        ):  # root's own files already satisfy the rule; the seam refuses root
            del self.env["CATALYST_ROLLOUT_REHEARSAL"]

    def private_base(self):
        """Where the guard makes its private tree for this host (guarded-rollout.sh: the host in the rehearsal, /run
        for root)."""
        return Path("/run") if os.geteuid() == 0 else self.root

    # ---- construction -------------------------------------------------------------------------------------------
    def _shims(self):
        docker = self.tools / "docker"
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        _script(self.tools / "df", 'cat "$ROLLOUT_HOST/df"')
        _script(
            self.adapters / "predeploy.sh",
            r"""
echo predeploy >> "$EVENTS"
[[ "$FAULT" != before_commit ]] || exit 11
touch "$CATALYST_DEPLOY_STATE/first-migration"
[[ "$FAULT" != partial_commit ]] || exit 12
case "$FAULT" in
  uncertain_state) echo unknown > "$CATALYST_DEPLOY_STATE/current-image";;
  compose_changed) echo "# edited during migration" >> "$CATALYST_COMPOSE_FILE";;
  target_image_not_rendered) echo "sha256:dddd" > "$ROLLOUT_HOST/config_image";;
  mail_network_at_start) echo worker > "$ROLLOUT_HOST/net-mail";;
  activation_after_migration) cp "$ROLLOUT_HOST/fence-activated.json" "$ROLLOUT_HOST/readback-fence.json";;
  publication_mount_after_migration) cp "$ROLLOUT_HOST/volumes-mounted.json" "$ROLLOUT_HOST/volumes.json";;
  swapped_after_verification) printf '#!/usr/bin/env bash\necho tampered-apply >> "$EVENTS"\n' > "$CATALYST_RELEASE_DIR/apply.sh";;
esac
""",
        )
        # A stand-in, but it records what the real receipt.sh needs beside it in the guard's private tree (0es.3: the real
        # one runs "$(dirname "$0")/smoke.sh", which the tree once did not carry, so the receipt read `fail` on a healthy
        # release).
        _script(
            self.adapters / "receipt.sh",
            r"""
echo receipt >> "$EVENTS"
if [[ -f "$(dirname "$0")/smoke.sh" && -x "$(dirname "$0")/smoke.sh" ]]; then beside=smoke_beside_receipt
else beside=smoke_missing_beside_receipt; fi
echo "$beside" >> "$ROLLOUT_HOST/receipt-sibling"
""",
        )
        _script(
            self.release / "apply.sh",
            r"""
echo "apply:$1" >> "$EVENTS"
# A program swapped in the release directory after the run began must never be the one that runs next.
[[ -z "${SWAP_SMOKE:-}" ]] || printf '#!/usr/bin/env bash\necho tampered-smoke >> "$EVENTS"\n' > "$CATALYST_RELEASE_DIR/smoke.sh"
for service in web worker; do
  echo "start:$service" >> "$EVENTS"
  [[ "$FAULT" != "${service}_failure" ]] || exit 13
done
fetcher="$1"
[[ "$FAULT" != running_old_image ]] || fetcher="$CATALYST_PREVIOUS_IMAGE"
egress="$1"
[[ "$FAULT" != egress_runs_old_image ]] || egress="$CATALYST_PREVIOUS_IMAGE"
# `docker compose ps` prints the image reference a container was made from: the bare id, or a name with a digest.
form=""
[[ ! -f "$ROLLOUT_HOST/image-prefix" ]] || form=$(cat "$ROLLOUT_HOST/image-prefix")
# The stack the release leaves: the services it did not stop (database and proxy; fixtures) alongside its own.
cp "$ROLLOUT_HOST/other-services" "$ROLLOUT_HOST/running"
printf 'web %s\nworker %s\n' "$form$1" "$form$1" >> "$ROLLOUT_HOST/running"
[[ "$FAULT" == fetcher_missing_at_serving ]] || printf 'fetcher %s\n' "$form$fetcher" >> "$ROLLOUT_HOST/running"
[[ "$FAULT" != two_workers ]] || echo "worker $1" >> "$ROLLOUT_HOST/running"
[[ "$FAULT" != two_fetchers ]] || echo "fetcher $1" >> "$ROLLOUT_HOST/running"
[[ "$FAULT" == egress_missing_at_serving ]] || printf 'egress %s\n' "$form$egress" >> "$ROLLOUT_HOST/running"
[[ "$FAULT" != two_egresses ]] || echo "egress $1" >> "$ROLLOUT_HOST/running"
[[ "$FAULT" != egress_unhealthy ]] || echo unhealthy > "$ROLLOUT_HOST/egress-health"
[[ "$FAULT" == pointer_not_switched ]] || echo "$1" > "$CATALYST_DEPLOY_STATE/current-image"
""",
        )
        _script(
            self.release / "smoke.sh",
            'echo smoke >> "$EVENTS"; [[ "$FAULT" != smoke_failure ]]',
        )
        # The estate's contract, including its request to switch back after a failed apply or smoke. No host adapter
        # may ever see that earlier image.
        _script(
            self.release / "deploy-wrapper.sh",
            r"""
previous=$(eval "$DW_CAPTURE_CMD")
if ! eval "$DW_DEPLOY_CMD \"\$1\"" || ! eval "$DW_SMOKE_CMD"; then
    echo revert-request >> "$EVENTS"
    eval "$DW_DEPLOY_CMD \"\$previous\"" || exit 3
    exit 4
fi
""",
        )
        shutil.copy2(self.production / "check-rollout", self.release / "check-rollout")

    def write_json(self, name, value):
        (self.host / name).write_text(json.dumps(value))

    def read_json(self, name):
        return json.loads((self.host / name).read_text())

    def change(self, name, mutator):
        value = self.read_json(name)
        mutator(value)
        self.write_json(name, value)

    def _fixtures(self):
        host = self.host
        # The real stack lists six services: the database and the proxy run their own pinned images, and egress runs the
        # Catalyst image the release recreates with web, worker and fetcher (dy7.16.5, dy7.16.7).
        host.joinpath("other-services").write_text(OTHER_SERVICES)
        host.joinpath("running").write_text(
            f"web {PREVIOUS}\nworker {PREVIOUS}\nfetcher {PREVIOUS}\negress {PREVIOUS}\n"
            + OTHER_SERVICES
        )
        host.joinpath("image_ids").write_text(f"{TARGET} \n")
        host.joinpath("df").write_text(
            "Filesystem 1B-blocks Avail\n/dev/fixture0 9999999999\n"
        )
        for name in ("mail", "fetch", "egress"):
            host.joinpath(f"net-{name}").write_text(
                "egress\n" if name != "mail" else ""
            )
        host.joinpath("blockers").write_text("")
        self.write_json("volumes.json", {
            n: [{"type": "volume", "source": "effects", "target": "/var/lib/catalyst/effects", "read_only": False}]
            for n in ("web", "worker", "fetcher", "egress")
        })  # fmt: skip
        mount = {"type": "bind", "source": "/srv/publication", "target": PUBLICATION, "read_only": True,
                 "bind": {"create_host_path": False}}  # fmt: skip
        self.write_json("volumes-mounted.json", {
            "web": [mount], "worker": [mount], "fetcher": [],
        })  # fmt: skip
        fence = {
            "activations": {
                "CATALYST_REPLY_INTERPRETATION_ACTIVATION": 0, "CATALYST_AGENT_CORRESPONDENCE_ACTIVATION": 0,
                "CATALYST_ASSESSMENT_LIVE_ACTIVATION": 0, "CATALYST_ROUTINE_ADVANCE_ACTIVATION": 0,
            },
            "switches": {
                "CATALYST_COMMUNITY_GRANTS_ENABLED": False, "CATALYST_HOLD_NOTICE_ENABLED": False,
                "CATALYST_ITEM_RESOLVER_ENABLED": False, "CATALYST_MAIL_TAKEOVER": False,
            },
            "modes": {
                "CATALYST_AGREEMENT_COUNTERSIGN": "manual", "CATALYST_RELEASE_MODE": "owner",
                "CATALYST_INTAKE_MODE": "invitation", "CATALYST_PROVISIONING_CREDENTIAL_MODE": "set_your_own",
                "CATALYST_ONBOARDING_HISTORY_MODE": "seven_sources",
            },
            "pauses": 0, "restore_hold": False,
        }  # fmt: skip
        self.write_json("readback-fence.json", fence)
        activated = json.loads(json.dumps(fence))
        activated["activations"]["CATALYST_ROUTINE_ADVANCE_ACTIVATION"] = 1
        self.write_json("fence-activated.json", activated)
        ledger = {"rows": 100, "queued": 3, "running_live_lease": 0, "running_expired_lease": 0, "uncertain": 0,
                  "held": 2, "done": 80, "max_id": 500, "db_now": "2026-12-16T10:00:00.000000Z"}  # fmt: skip
        journal = {
            "configured": True,
            "readable": True,
            "seq": 12,
            "hash": "e" * 64,
            "id": "journal-synthetic-0001",
        }
        sets = {name: [] for name in UNCERTAIN_SOURCES}
        self.write_json("readback-effects.json", {
            "ledger": ledger, "uncertain": {"sets": sets, "too_many": False}, "journal": journal,
            "evidence": {"max_ids": dict(EVIDENCE_MAX_IDS), "retries": {"digests": ["a" * 16], "too_many": False}},
        })  # fmt: skip
        # Serving: more rows, a send_begun entry and what finished since the fence. An identity confirmation and the
        # filing of a mail copy are not guarded effects: a release that sends them is not refused.
        self.write_json("readback-effects.serving.json", {
            "ledger": {**ledger, "rows": 103, "max_id": 503},
            "uncertain": {"sets": sets, "too_many": False},
            "journal": {**journal, "seq": 13, "hash": "f" * 64},
            "since": {
                "ledger": {
                    "done": {"guarded": {}, "exempt": {"send_message.identity_confirmation": 1}, "allowed": {"file_copy": 2}},
                    "failed": {"guarded": {}, "exempt": {}, "allowed": {}},
                },
                "journal": {"ancestor": True, "code": "", "new_kinds": {"send_begun": 1}},
                # The identity confirmation's own rows, the begun marker of its send and a credential series opened (and
                # not sent): the effect evidence of a release that did nothing a guard holds.
                "evidence": {
                    **{name: {"guarded": {}, "exempt": {}, "allowed": {}} for name in EVIDENCE_SOURCES},
                    "outbound_message": {"guarded": {}, "exempt": {"send_message.identity_confirmation": 1}, "allowed": {}},
                    "credential_setup": {"guarded": {}, "exempt": {}, "allowed": {"opened": 1}},
                    "journal": {"sends": {"exempt": 1, "guarded": 0}, "community_grants": 0},
                },
            },
        })  # fmt: skip
        existing = {k: {"exists": True, "rolsuper": False, "rolcreaterole": False, "rolcreatedb": False,
                        "rolbypassrls": False, "rolreplication": False} for k in ROLES}  # fmt: skip
        self.write_json("readback-roles.json", {
            "roles": existing,
            "contract": {k: True for k in CONTRACT},
            "source": {"readable_tables": 12, "writable_tables": 0, "schema_create": False},
            "capture_identity": {"readable_tables": 3, "writable_tables": 0, "schema_create": False},
            "capture_correspondence": {"readable_tables": 17, "writable_tables": 0, "schema_create": False},
            "capture_agreements": {"readable_tables": 11, "writable_tables": 0, "schema_create": False},
            "capture_flask_history": {"readable_tables": 4, "writable_tables": 0, "schema_create": False},
            "capture_membership": {"readable_tables": 6, "writable_tables": 0, "schema_create": False},
            "capture_mailbox": {"readable_tables": 6, "writable_tables": 0, "schema_create": False},
            "member_of": {}, "current_user_is_app": True,
        })  # fmt: skip
        # The same readback before the first migration (the old schema): every role exists, and the grants that only the
        # migration creates are not there yet. The preflight asks only for existence, so none of this may refuse it.
        self.write_json("readback-roles.preflight.json", {
            "roles": json.loads(json.dumps(existing)),
            "contract": {k: False for k in CONTRACT},
            "source": {"readable_tables": 0, "writable_tables": 0, "schema_create": False},
            "capture_identity": {"readable_tables": 0, "writable_tables": 0, "schema_create": False},
            "capture_correspondence": {"readable_tables": 0, "writable_tables": 0, "schema_create": False},
            "capture_agreements": {"readable_tables": 0, "writable_tables": 0, "schema_create": False},
            "capture_flask_history": {"readable_tables": 0, "writable_tables": 0, "schema_create": False},
            "capture_membership": {"readable_tables": 0, "writable_tables": 0, "schema_create": False},
            "capture_mailbox": {"readable_tables": 0, "writable_tables": 0, "schema_create": False},
            "member_of": {}, "current_user_is_app": True,
        })  # fmt: skip
        self.write_json("readback-custody.json", {
            "parts": {"custody": {"configured": True, "anomalies": []}, "journal": {"configured": True, "anomalies": []}},
            "anomalies": [],
        })  # fmt: skip
        absent = {
            "directory_present": False,
            "trusted": False,
            "hold_marker": False,
            "receipts": 0,
            "guard_hold": False,
        }
        self.write_json("readback-publication.json", absent)
        receipt = {"commit": REVISION, "schema_heads": {}, "migrations_pending": 0, "held_actions": {},
                   "forward_only": [], "intake_mode": "invitation"}  # fmt: skip
        self.write_json("receipt.json", receipt)
        self.write_json("readback-serving.serving.json", {
            "receipt": receipt, "heartbeat": {"configured": True, "age_seconds": 3}, "anomalies": [],
        })  # fmt: skip
        self.backup_receipt(hours=1)
        self.drill_receipt(days=1)
        now = _now()
        self.evidence = {
            "schema": "catalyst-rollout-evidence.v1", "deploy_id": DEPLOY_ID, "commit": REVISION, "target": TARGET,
            "previous": PREVIOUS, "window": {"start": _stamp(now - timedelta(hours=1)), "end": _stamp(now + timedelta(hours=1))},
            "recovery_point_ref": "recovery:synthetic-0001", "restore_drill_ref": "drill:synthetic-0001",
            "rehearsal_ref": "rehearsal:synthetic-0001",
            "storage": {"path": str(self.root / "storage"), "source": "/dev/fixture0", "min_free_bytes": 1_000_000},
            "compose_sha256": _sha(self.compose_file.read_bytes()),
            "publication_mode": "fail_closed", "owner_approval_ref": "approval:synthetic-0001",
            "activations_approved": {}, "accepted_uncertain": {"count": 0, "ref": ""}, "anomaly_allow_list": [],
        }  # fmt: skip

    def backup_receipt(self, hours):
        finished = time.time() - hours * 3600
        (self.root / "backups" / "receipt.json").write_text(json.dumps({
            "result": "pass", "status": "success", "started_at": finished - 60, "finished_at": finished,
            "name": "synthetic-backup", "manifest_sha256": "f" * 64, "effect_journal_error": "",
        }))  # fmt: skip

    def drill_receipt(self, days, **changes):
        """The receipt scripts/production_restore.sh writes for a real set, of the journal that is live on this host."""
        (self.root / "drills" / "drill.json").write_text(json.dumps({
            "schema": "catalyst-production-restore.v1", "result": "pass", "commit": REVISION,
            "at": _stamp(_now() - timedelta(days=days)), "source_set": "catalyst-synthetic-set",
            "manifest_sha256": "f" * 64, "journal_id": "journal-synthetic-0001", "host": "production",
            "recovery_seconds": 60, "restore_seconds": 20, **changes,
        }))  # fmt: skip

    # ---- the manifest -------------------------------------------------------------------------------------------
    def inputs(self):
        """Every file the guard sources or executes, by its manifest name."""
        return {
            "guarded-rollout.sh": self.production / "guarded-rollout.sh",
            **{n: self.release / n for n in RELEASE_INPUTS},
            **{f"adapters/{n}": self.adapters / n for n in ADAPTER_INPUTS},
            **{f"config/{n}": self.config / n for n in CONFIG_INPUTS},
        }

    def protect(self):
        """What the release operator's installation guarantees: directories and files writable by their owner alone
        (whatever the umask)."""
        for directory in [self.root, *(p for p in self.root.rglob("*") if p.is_dir())]:
            directory.chmod(0o755)
        for name, path in self.inputs().items():
            if path.exists():
                data = name == "rollout-evidence.json" or name.endswith(".py")
                path.chmod(0o640 if data else 0o750)
        # The guard reads one more file that is not a manifest name: the reviewed readback beside itself, which it
        # compares with the release's copy. It is copied from the checkout like the rest, so its mode must be set here too
        # (a checkout with group-writable files, as the dev box has, would otherwise be refused as not protected).
        if self.reviewed_readback.exists():
            self.reviewed_readback.chmod(0o750)
        manifest = self.release / "MANIFEST.sha256"
        if manifest.exists():
            manifest.chmod(0o640)

    def seal(self, extra=None, digest=True, omit=()):
        self.protect()
        (self.release / "rollout-evidence.json").write_text(
            json.dumps(self.evidence, sort_keys=True)
        )
        lines = [
            f"{_sha(path.read_bytes())}  {name}\n"
            for name, path in sorted(self.inputs().items())
            if name not in omit
        ]
        lines += extra or []
        manifest = self.release / "MANIFEST.sha256"
        manifest.write_text("".join(lines))
        self.protect()
        if digest:
            self.env["CATALYST_RELEASE_MANIFEST_SHA256"] = _sha(manifest.read_bytes())

    # ---- running ------------------------------------------------------------------------------------------------
    def run(self, fault="none", command="run"):
        completed = subprocess.run(
            ["bash", str(self.production / "guarded-rollout.sh"), command, TARGET],
            env={**self.env, "FAULT": fault},
            capture_output=True,
            text=True,
            timeout=60,
        )
        return Result(completed, self.events.read_text().splitlines())

    def prepare(self, fault="none"):
        spec = FAULTS.get(fault)
        if spec and spec.mutate:
            spec.mutate(self)
        self.seal()
        if spec and spec.tamper:
            spec.tamper(self)

    def run_fault(self, fault):
        self.prepare(fault)
        return self.run(fault)


# ---- faults: one changed fact each ---------------------------------------------------------------------------------
def _evidence(**changes):
    return lambda w: w.evidence.update(changes)


def _readback(name, mutator):
    return lambda w: w.change(name, mutator)


def _text(name, content):
    return lambda w: w.host.joinpath(name).write_text(content)


def _stale_backup(w):
    w.backup_receipt(hours=30)


def _stale_drill(w):
    w.drill_receipt(days=40)


def _synthetic_drill(w):
    """The receipt the staging stack's own synthetic drill writes (scripts/restore_drill.sh), put on this host."""
    (w.root / "drills" / "drill.json").write_text(json.dumps({
        "scope": "synthetic", "result": "pass", "commit": REVISION, "at": _stamp(_now() - timedelta(hours=1)),
        "backup_seconds": 10, "recovery_seconds": 60,
    }))  # fmt: skip


def _drill_exception(w, minutes=30, owner_ref=None, stale=True, **extra):
    """The owner exception for a missing restore-drill receipt (2026-12-18): the receipt is made stale (the fact the
    exception is for) unless `stale` is false, and the evidence carries an exception that expires `minutes` from now."""
    if stale:
        w.drill_receipt(days=40)
    w.evidence["restore_drill_exception"] = {
        "owner_ref": owner_ref or w.evidence["restore_drill_ref"],
        "expires_at": _stamp(_now() + timedelta(minutes=minutes)),
        **extra,
    }


def _drill_exception_with_a_stale_backup(w):
    _drill_exception(w)
    w.backup_receipt(hours=30)


def _drill_exception_uses(w, record):
    """The host's record of deploys that already used an owner exception (single use per reference)."""
    _drill_exception(w)
    path = w.wrapper / "restore-drill-exception-uses.json"
    path.write_text(record if isinstance(record, str) else json.dumps(record))


def _change_df(source=None, avail=None):
    return lambda w: w.host.joinpath("df").write_text(
        f"Filesystem 1B-blocks Avail\n{source or '/dev/fixture0'} {avail or 9999999999}\n"
    )


def _drop_approval(w):
    w.evidence.pop("owner_approval_ref")


def _mount_in_config(w):
    w.host.joinpath("volumes.json").write_text(
        w.host.joinpath("volumes-mounted.json").read_text()
    )


def _signed_publication(w):
    w.evidence["publication_mode"] = "signed"
    _mount_in_config(w)
    w.write_json("readback-publication.json", {
        "directory_present": True, "trusted": True, "hold_marker": False, "receipts": 3, "guard_hold": False,
    })  # fmt: skip


def _foreign_running(w):
    w.host.joinpath("running").write_text(
        f"web {PREVIOUS}\nworker {OTHER}\nfetcher {PREVIOUS}\n"
    )


def _running(**release_services):
    """The baseline stack with the release services' images changed (None leaves a service out); the database and the
    proxy as the real stack lists them unless a case replaces them."""

    def mutate(w):
        images = {
            "web": PREVIOUS,
            "worker": PREVIOUS,
            "fetcher": PREVIOUS,
            "egress": PREVIOUS,
        }
        images.update(release_services)
        lines = "".join(f"{n} {i}\n" for n, i in images.items() if i is not None)
        w.host.joinpath("running").write_text(lines + OTHER_SERVICES)

    return mutate


def _other_services_run_other_images(w):
    """Not the release's concern: the database and the proxy may run anything, before and after."""
    other = f"db postgres:16.16@sha256:{'1' * 64}\nproxy {OTHER}\n"
    w.host.joinpath("other-services").write_text(other)
    w.host.joinpath("running").write_text(
        f"web {PREVIOUS}\nworker {PREVIOUS}\nfetcher {PREVIOUS}\negress {PREVIOUS}\n"
        + other
    )


def _image_forms(w):
    """`docker compose ps` prints a bare image id, `name@sha256:...` or `name:tag@sha256:...`; all three are the digest."""
    w.host.joinpath("running").write_text(
        f"web {PREVIOUS}\nworker catalyst@{PREVIOUS}\n"
        f"fetcher registry.example.test/catalyst:1.2@{PREVIOUS}\n"
        f"egress {PREVIOUS}\n" + OTHER_SERVICES
    )
    w.host.joinpath("image-prefix").write_text("registry.example.test/catalyst:1.2@")


def _closed_window(w):
    old = _now() - timedelta(days=2)
    w.evidence["window"] = {
        "start": _stamp(old),
        "end": _stamp(old + timedelta(hours=1)),
    }


def _serving(mutator):
    return lambda w: w.change("readback-serving.serving.json", mutator)


def _effects_serving(mutator):
    return lambda w: w.change("readback-effects.serving.json", mutator)


def _tamper(name):
    return lambda w: (w.release / name).write_text(
        (w.release / name).read_text() + "\n# tampered\n"
    )


def _stand_in_readback(w):
    stand_in = w.release / "check-rollout"
    stand_in.write_text('#!/usr/bin/env bash\necho "check-rollout: $1 ok"\n')
    stand_in.chmod(0o750)
    w.seal()  # a manifest that blesses the stand-in: only the reviewed-program comparison can refuse it


def _open_release(w):
    w.release.chmod(0o777)


def _wrong_digest(w):
    w.env["CATALYST_RELEASE_MANIFEST_SHA256"] = "0" * 64


def _no_digest(w):
    w.env.pop("CATALYST_RELEASE_MANIFEST_SHA256", None)


def _extra_entry(w):
    w.seal(extra=[f"{'1' * 64}  extra-program.sh\n"], digest=False)
    w.env["CATALYST_RELEASE_MANIFEST_SHA256"] = _sha(
        (w.release / "MANIFEST.sha256").read_bytes()
    )


def _tamper_evidence(w):
    (w.release / "rollout-evidence.json").write_text(
        json.dumps({**w.evidence, "owner_approval_ref": "approval:forged-0001"})
    )


def _evidence_for_another_release(
    w,
):  # sealed correctly by the manifest, yet bound to a different deploy
    w.evidence["deploy_id"] = "another-release"


def _tamper_file(path_of):
    return lambda w: path_of(w).write_text(path_of(w).read_text() + "\n# tampered\n")


def _add_mount(service, target, **extra):
    def mutate(w):
        mount = {
            "type": "bind",
            "source": "/srv/other",
            "target": target,
            "read_only": True,
            **extra,
        }
        w.change("volumes.json", lambda v: v.setdefault(service, []).append(mount))

    return mutate


def _both(*mutators):
    return lambda w: [m(w) for m in mutators]


def _omit_adapter(w):
    w.seal(
        omit=("adapters/lib.sh",)
    )  # a manifest that does not list a file the guard sources


def _no_rehearsal_seam(w):
    w.env.pop(
        "CATALYST_ROLLOUT_REHEARSAL", None
    )  # the production rule: inputs owned by root, and nobody else


def _wrong_rehearsal_seam(w):
    w.env["CATALYST_ROLLOUT_REHEARSAL"] = "4294967294"


def _outside_state_dir(w):
    w.env["CATALYST_ROLLOUT_REHEARSAL"] = str(os.geteuid())
    w.env["DW_STATE_DIR"] = "/var/tmp/outside-the-rehearsal-host"


def _outside_compose_file(w):
    w.env["CATALYST_ROLLOUT_REHEARSAL"] = str(os.geteuid())
    w.env["CATALYST_COMPOSE_FILE"] = "/var/tmp/outside-the-rehearsal-host.yaml"


def _mktemp_shim(body):
    """A `mktemp` ahead of the real one on PATH, to put the private tree where the guard must refuse it (L1)."""
    return lambda w: _script(w.tools / "mktemp", body)


def _open_ancestor(w):
    (w.root / "deploy" / "staging").chmod(
        0o777
    )  # a parent of the adapters, writable by anyone


def _serving_since(mutator):
    return lambda w: w.change(
        "readback-effects.serving.json", lambda e: mutator(e["since"])
    )


def _evidence_since(source, bucket, label, count=1):
    """Serving: `count` rows of `label` in `bucket` of the effect evidence `source` (dy7.16.3)."""
    return _serving_since(
        lambda since: since["evidence"][source][bucket].update({label: count})
    )


def _journal_evidence(**changes):
    return _serving_since(lambda since: since["evidence"]["journal"].update(changes))


FAULTS = {
    # The stand-in steps that existed before the readback: a failure in the migration, the switch or the smoke.
    "wrong_image": Fault("preflight", None),
    "before_commit": Fault("migrate", None),
    "partial_commit": Fault("migrate", None),
    "grant_failure": Fault("migrate", None),
    "unexpected_schema": Fault("migrate", None),
    "uncertain_state": Fault("migrate", None),
    "worker_failure": Fault("apply", None),
    "web_failure": Fault("apply", None),
    "smoke_failure": Fault("apply", None),
    # preflight
    "missing_storage": Fault(
        "preflight", "storage_identity_differs", _change_df(source="/dev/other")
    ),
    "low_storage": Fault("preflight", "storage_capacity_low", _change_df(avail=10)),
    "missing_publication": Fault(
        "preflight", "fail_closed_needs_owner_approval", _drop_approval
    ),
    "publication_mounted_in_fail_closed_mode": Fault(
        "preflight", "publication_present_in_fail_closed_mode", _mount_in_config
    ),
    "stale_recovery_receipt": Fault(
        "preflight", "recovery_receipt_stale_or_missing", _stale_backup
    ),
    "stale_drill_receipt": Fault(
        "preflight", "restore_drill_receipt_stale_or_missing", _stale_drill
    ),
    # 9kg.78.9: only a real production restore counts, and only one of the journal that is live here.
    "synthetic_drill_receipt": Fault(
        "preflight", "restore_drill_receipt_stale_or_missing", _synthetic_drill
    ),
    "restore_receipt_of_another_journal": Fault(
        "preflight",
        "restore_drill_receipt_stale_or_missing",
        lambda w: w.drill_receipt(days=1, journal_id="journal-synthetic-0002"),
    ),
    "restore_receipt_of_a_recovery_host": Fault(
        "preflight",
        "restore_drill_receipt_stale_or_missing",
        lambda w: w.drill_receipt(days=1, host="recovery"),
    ),
    "restore_receipt_of_a_failed_restore": Fault(
        "preflight",
        "restore_drill_receipt_stale_or_missing",
        lambda w: w.drill_receipt(days=1, result="fail"),
    ),
    "activation_unapproved": Fault(
        "preflight",
        "activation_differs_from_the_approved_set",
        _readback(
            "readback-fence.json",
            lambda f: f["activations"].update(CATALYST_ROUTINE_ADVANCE_ACTIVATION=1),
        ),
    ),
    "history_mode_approved_but_not_running": Fault(
        "preflight",
        "activation_differs_from_the_approved_set",
        _evidence(
            activations_approved={"CATALYST_ONBOARDING_HISTORY_MODE": "v2_records"}
        ),
    ),
    "unknown_fence_name": Fault(
        "preflight",
        "fence_names_differ_from_this_review",
        _readback(
            "readback-fence.json",
            lambda f: f["switches"].update(CATALYST_NEW_THING_ENABLED=False),
        ),
    ),
    "restore_hold_at_preflight": Fault(
        "preflight",
        "restore_hold_in_force",
        _readback("readback-fence.json", lambda f: f.update(restore_hold=True)),
    ),
    "running_image_unexpected": Fault(
        "preflight", "running_image_is_not_the_baseline", _foreign_running
    ),
    "fetcher_runs_another_image_at_preflight": Fault(
        "preflight", "running_image_is_not_the_baseline", _running(fetcher=OTHER)
    ),
    "web_runs_an_undigested_image_at_preflight": Fault(
        "preflight",
        "running_image_is_not_the_baseline",
        _running(web="catalyst:latest"),
    ),
    "fetcher_missing_at_preflight": Fault(
        "preflight", "baseline_stack_not_serving", _running(fetcher=None)
    ),
    "egress_runs_another_image_at_preflight": Fault(
        "preflight", "running_image_is_not_the_baseline", _running(egress=OTHER)
    ),
    "egress_missing_at_preflight": Fault(
        "preflight", "baseline_stack_not_serving", _running(egress=None)
    ),
    "compose_definition_differs": Fault(
        "preflight", "compose_definition_differs", _evidence(compose_sha256="9" * 64)
    ),
    "window_closed": Fault("preflight", "outside_maintenance_window", _closed_window),
    "evidence_for_another_release": Fault(
        "preflight", "evidence_not_bound_to_this_release", _evidence_for_another_release
    ),
    "approved_activation_is_unknown": Fault(
        "preflight",
        "approved_activation_is_unknown",
        _evidence(activations_approved={"CATALYST_UNKNOWN_ACTIVATION": 1}),
    ),
    "baseline_stack_not_serving": Fault(
        "preflight", "baseline_stack_not_serving", _text("running", f"web {PREVIOUS}\n")
    ),
    "image_is_not_the_target": Fault(
        "preflight", "image_is_not_the_target", _text("image_ids", f"{OTHER} \n")
    ),
    "storage_unreadable": Fault(
        "preflight", "storage_unreadable", _text("df", "garbage\n")
    ),
    "evidence_schema": Fault("preflight", "evidence_schema", _evidence(schema="other")),
    "evidence_storage": Fault(
        "preflight",
        "evidence_storage",
        _evidence(storage={"path": "/x", "source": "", "min_free_bytes": 0}),
    ),
    "evidence_window": Fault(
        "preflight",
        "evidence_window",
        _evidence(
            window={"start": "2026-01-02T00:00:00Z", "end": "2026-01-01T00:00:00Z"}
        ),
    ),
    "evidence_publication_mode": Fault(
        "preflight",
        "evidence_publication_mode",
        _evidence(publication_mode="sometimes"),
    ),
    "evidence_accepted_uncertain": Fault(
        "preflight",
        "evidence_accepted_uncertain",
        _evidence(accepted_uncertain={"count": 1, "ref": ""}),
    ),
    "evidence_anomaly_allow_list": Fault(
        "preflight",
        "evidence_anomaly_allow_list",
        _evidence(anomaly_allow_list=["Bad Code"]),
    ),
    "evidence_activations_approved": Fault(
        "preflight", "evidence_activations_approved", _evidence(activations_approved=[])
    ),
    "evidence_recovery_point_ref": Fault(
        "preflight", "evidence_recovery_point_ref", _evidence(recovery_point_ref="")
    ),
    # The owner exception covers the missing restore-drill receipt only (2026-12-18).
    "drill_exception_expired": Fault(
        "preflight",
        "restore_drill_receipt_stale_or_missing",
        lambda w: _drill_exception(w, minutes=-5),
    ),
    "drill_exception_outlives_the_window": Fault(
        "preflight",
        "restore_drill_receipt_stale_or_missing",
        lambda w: _drill_exception(w, minutes=120),
    ),
    "drill_exception_for_another_reference": Fault(
        "preflight",
        "evidence_restore_drill_exception",
        lambda w: _drill_exception(w, owner_ref="owner:synthetic-other-0002"),
    ),
    "drill_exception_malformed": Fault(
        "preflight",
        "evidence_restore_drill_exception",
        lambda w: _drill_exception(w, extra_key="x"),
    ),
    "drill_exception_does_not_excuse_the_backup": Fault(
        "preflight",
        "recovery_receipt_stale_or_missing",
        _drill_exception_with_a_stale_backup,
    ),
    "drill_exception_already_used_by_another_deploy": Fault(
        "preflight",
        "restore_drill_exception_already_used",
        lambda w: _drill_exception_uses(
            w, {w.evidence["restore_drill_ref"]: "an-earlier-release"}
        ),
    ),
    "drill_exception_use_record_unreadable": Fault(
        "preflight",
        "restore_drill_exception_record_unreadable",
        lambda w: _drill_exception_uses(w, "{not json"),
    ),
    "signed_directory_held": Fault(
        "preflight",
        "publication_directory_untrusted_or_held",
        lambda w: (
            _signed_publication(w),
            w.change("readback-publication.json", lambda p: p.update(hold_marker=True)),
        ),
    ),
    "signed_mount_writable": Fault(
        "preflight",
        "publication_mounts_not_read_only_in_web_and_worker",
        lambda w: (
            _signed_publication(w),
            w.change("volumes.json", lambda v: v["worker"][0].update(read_only=False)),
        ),
    ),
    "publication_parent_mounted_in_another_service": Fault(
        "preflight",
        "publication_present_in_fail_closed_mode",
        _add_mount("db", "/run/catalyst"),
    ),
    "publication_child_mounted": Fault(
        "preflight",
        "publication_present_in_fail_closed_mode",
        _add_mount("fetcher", PUBLICATION + "/inner"),
    ),
    "publication_parent_volume_with_the_directory_present": Fault(
        "preflight",
        "publication_present_in_fail_closed_mode",
        _both(
            _add_mount("web", "/run/catalyst", type="volume", source="socket"),
            lambda w: w.write_json(
                "readback-publication.json",
                {
                    "directory_present": True,
                    "trusted": False,
                    "hold_marker": False,
                    "receipts": 0,
                    "guard_hold": False,
                },
            ),  # fmt: skip
        ),
    ),
    "publication_mounted_in_another_service": Fault(
        "preflight",
        "publication_present_in_fail_closed_mode",
        _add_mount("db", PUBLICATION),
    ),
    "signed_mount_in_another_service": Fault(
        "preflight",
        "publication_mounts_not_read_only_in_web_and_worker",
        _both(_signed_publication, _add_mount("db", PUBLICATION + "/copy")),
    ),
    # fenced
    "ledger_facts_missing": Fault(
        "fenced",
        "ledger_facts_unreadable",
        _readback("readback-effects.json", lambda e: e["ledger"].pop("max_id")),
    ),
    "baseline_lost": Fault("fenced", "baseline_missing"),
    "baseline_other_release": Fault("fenced", "baseline_not_this_release"),
    "in_flight_action": Fault(
        "fenced",
        "in_flight_actions_not_reconciled",
        _readback(
            "readback-effects.json", lambda e: e["ledger"].update(running_live_lease=1)
        ),
    ),
    "uncertain_effect": Fault(
        "fenced",
        "uncertain_effects_differ_from_the_accepted_reconciliation",
        _readback(
            "readback-effects.json",
            lambda e: e["uncertain"]["sets"].update(ledger=["1" * 16, "2" * 16]),
        ),
    ),
    "sending_attempt_at_fence": Fault(
        "fenced",
        "uncertain_effects_differ_from_the_accepted_reconciliation",
        _readback(
            "readback-effects.json",
            lambda e: e["uncertain"]["sets"].update(outbound_message=["3" * 16]),
        ),
    ),
    "credential_round_uncertain_at_fence": Fault(
        "fenced",
        "uncertain_effects_differ_from_the_accepted_reconciliation",
        _readback(
            "readback-effects.json",
            lambda e: e["uncertain"]["sets"].update(credential_setup=["4" * 16]),
        ),
    ),
    "journal_record_begun_at_fence": Fault(
        "fenced",
        "uncertain_effects_differ_from_the_accepted_reconciliation",
        _readback(
            "readback-effects.json",
            lambda e: e["uncertain"]["sets"].update(journal=["5" * 16]),
        ),
    ),
    "uncertain_set_too_large": Fault(
        "fenced",
        "uncertain_set_too_large",
        _readback(
            "readback-effects.json", lambda e: e["uncertain"].update(too_many=True)
        ),
    ),
    "uncertain_facts_missing": Fault(
        "fenced",
        "uncertain_facts_unreadable",
        _readback("readback-effects.json", lambda e: e.pop("uncertain")),
    ),
    "mail_network_attached": Fault(
        "fenced", "mail_network_attached", _text("net-mail", "worker\n")
    ),
    "provider_network_attached": Fault(
        "fenced", "provider_network_attached", _text("net-fetch", "fetcher\n")
    ),
    "journal_unreadable": Fault(
        "fenced",
        "effect_journal_unreadable",
        _readback(
            "readback-effects.json", lambda e: e["journal"].update(readable=False)
        ),
    ),
    # migrated
    "source_role_writable": Fault(
        "migrate",
        "source_role_grants_differ",
        _readback(
            "readback-roles.json", lambda r: r["source"].update(writable_tables=1)
        ),
    ),
    "capture_role_writable": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_identity"].update(writable_tables=1),
        ),
    ),
    "capture_role_can_create": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_identity"].update(schema_create=True),
        ),
    ),
    "capture_role_has_no_grants": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_identity"].update(readable_tables=0),
        ),
    ),
    "capture_correspondence_role_writable": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_correspondence"].update(writable_tables=1),
        ),
    ),
    "capture_correspondence_role_can_create": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_correspondence"].update(schema_create=True),
        ),
    ),
    "capture_correspondence_role_has_no_grants": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_correspondence"].update(readable_tables=0),
        ),
    ),
    "capture_agreements_role_writable": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_agreements"].update(writable_tables=1),
        ),
    ),
    "capture_agreements_role_can_create": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_agreements"].update(schema_create=True),
        ),
    ),
    "capture_agreements_role_has_no_grants": Fault(
        "migrate",
        "capture_role_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["capture_agreements"].update(readable_tables=0),
        ),
    ),
    "role_attribute": Fault(
        "migrate",
        "database_role_has_an_elevated_attribute",
        _readback(
            "readback-roles.json", lambda r: r["roles"]["app"].update(rolcreatedb=True)
        ),
    ),
    "database_role_missing": Fault(
        "migrate",
        "database_role_missing",
        _readback(
            "readback-roles.json", lambda r: r["roles"]["source"].update(exists=False)
        ),
    ),
    # preflight (dy7.9.3 review): a role the target image declares and the database lacks is refused before anything is
    # stopped, not by the migration after the fence
    "database_role_missing_before_the_fence": Fault(
        "preflight",
        "database_role_missing",
        _readback(
            "readback-roles.preflight.json",
            lambda r: r["roles"]["capture_identity"].update(exists=False),
        ),
    ),
    "database_capture_correspondence_role_missing_before_the_fence": Fault(
        "preflight",
        "database_role_missing",
        _readback(
            "readback-roles.preflight.json",
            lambda r: r["roles"]["capture_correspondence"].update(exists=False),
        ),
    ),
    "database_capture_agreements_role_missing_before_the_fence": Fault(
        "preflight",
        "database_role_missing",
        _readback(
            "readback-roles.preflight.json",
            lambda r: r["roles"]["capture_agreements"].update(exists=False),
        ),
    ),
    "database_role_undeclared_before_the_fence": Fault(
        "preflight",
        "database_role_missing",
        _readback(
            "readback-roles.preflight.json",
            lambda r: r["roles"].pop("capture_identity"),
        ),
    ),
    "database_role_inherits": Fault(
        "migrate",
        "database_role_inherits_another_catalyst_role",
        _readback(
            "readback-roles.json", lambda r: r.update(member_of={"app": ["owner"]})
        ),
    ),
    "grants_differ": Fault(
        "migrate",
        "runtime_or_retention_grants_differ",
        _readback(
            "readback-roles.json",
            lambda r: r["contract"].update(app_no_schema_create=False),
        ),
    ),
    "migrated_wrong_commit": Fault(
        "migrate",
        "target_commit_differs",
        _readback("receipt.json", lambda r: r.update(commit="0" * 40)),
    ),
    "runtime_role_not_app": Fault(
        "migrate",
        "readback_not_run_as_the_runtime_role",
        _readback("readback-roles.json", lambda r: r.update(current_user_is_app=False)),
    ),
    "custody_anomaly": Fault(
        "migrate",
        "custody_or_journal_anomaly",
        _readback(
            "readback-custody.json", lambda c: c.update(anomalies=["custody.key_lost"])
        ),
    ),
    "pending_migrations": Fault(
        "migrate",
        "migrations_pending",
        _readback("receipt.json", lambda r: r.update(migrations_pending=1)),
    ),
    "forward_only_blocker": Fault(
        "migrate",
        "forward_only_migration_blocks_the_baseline",
        _text("blockers", "agreements.0014_one_current_template"),
    ),
    "compose_changed": Fault("migrate", "compose_definition_changed_during_migration"),
    "target_image_not_rendered": Fault("migrate", "worker_image_is_not_the_target"),
    # before-start: what changed between the migration and the switch
    "publication_mount_after_migration": Fault(
        "before-start", "publication_present_in_fail_closed_mode"
    ),
    "activation_after_migration": Fault(
        "before-start", "activation_differs_from_the_approved_set"
    ),
    "mail_network_at_start": Fault("before-start", "mail_network_attached"),
    # serving
    "readiness_failure": Fault(
        "serving",
        "health_anomaly_not_on_the_allow_list",
        _serving(lambda s: s.update(anomalies=["queue.backlog"])),
    ),
    "two_workers": Fault("serving", "not_exactly_one_worker"),
    "running_old_image": Fault("serving", "running_image_is_not_the_target"),
    "two_fetchers": Fault("serving", "web_or_fetcher_count"),
    "fetcher_missing_at_serving": Fault("serving", "web_or_fetcher_count"),
    "egress_runs_old_image": Fault("serving", "running_image_is_not_the_target"),
    "egress_missing_at_serving": Fault("serving", "egress_count"),
    "two_egresses": Fault("serving", "egress_count"),
    "egress_unhealthy": Fault("serving", "egress_not_healthy"),
    "pointer_not_switched": Fault("serving", "pointer_is_not_the_target"),
    "heartbeat_missing": Fault(
        "serving",
        "worker_heartbeat_missing",
        _serving(lambda s: s["heartbeat"].update(age_seconds=None)),
    ),
    "serving_wrong_commit": Fault(
        "serving",
        "serving_commit_differs",
        _serving(lambda s: s["receipt"].update(commit="0" * 40)),
    ),
    "guarded_effect_completed": Fault(
        "serving",
        "guarded_effect_completed_since_the_fence",
        _serving_since(
            lambda since: since["ledger"]["done"]["guarded"].update(send_message=1)
        ),
    ),
    "guarded_effect_failed": Fault(
        "serving",
        "guarded_effect_failed_since_the_fence",
        _serving_since(
            lambda since: since["ledger"]["failed"]["guarded"].update(
                send_verification=1
            )
        ),
    ),
    "journal_not_a_descendant": Fault(
        "serving",
        "effect_journal_not_descended_from_the_fenced_head",
        _serving_since(
            lambda since: since["journal"].update(
                ancestor=False, code="journal_mismatch", new_kinds={}
            )
        ),
    ),
    "unexpected_journal_entry": Fault(
        "serving",
        "unexpected_effect_journal_entry",
        _serving_since(
            lambda since: since["journal"]["new_kinds"].update(agreement_countersign=1)
        ),
    ),
    # a genesis entry is the first entry of an empty journal; in a journal that already held entries it is a replacement
    "genesis_in_a_journal_that_was_not_empty": Fault(
        "serving",
        "unexpected_effect_journal_entry",
        _serving_since(lambda since: since["journal"]["new_kinds"].update(genesis=1)),
    ),
    "effect_facts_missing": Fault(
        "serving",
        "effect_facts_unreadable",
        _effects_serving(lambda e: e.pop("since")),
    ),
    # dy7.16.3: effect evidence that is not a finished ledger row. A message row still `sending` or queued, a Documenso or
    # mailbox attempt, a countersignature claim, a credential series sent, a guarded ledger row left running or retried,
    # a guarded send begun and a community grant in the journal, each after the fence, are a leaked guarded effect.
    "guarded_outbound_message_row": Fault(
        "serving",
        "guarded_outbound_message_since_the_fence",
        _evidence_since("outbound_message", "guarded", "send_message"),
    ),
    "guarded_documenso_attempt_row": Fault(
        "serving",
        "guarded_envelope_attempt_since_the_fence",
        _evidence_since("envelope_attempt", "guarded", "create"),
    ),
    "guarded_countersign_claim_row": Fault(
        "serving",
        "guarded_countersign_claim_since_the_fence",
        _evidence_since("countersign_claim", "guarded", "claim"),
    ),
    "guarded_mailbox_attempt_row": Fault(
        "serving",
        "guarded_provisioning_attempt_since_the_fence",
        _evidence_since("provisioning_attempt", "guarded", "create"),
    ),
    "guarded_credential_series_sent": Fault(
        "serving",
        "guarded_credential_setup_since_the_fence",
        _evidence_since("credential_setup", "guarded", "advanced"),
    ),
    "guarded_ledger_row_left_running": Fault(
        "serving",
        "guarded_ledger_row_in_flight_since_the_fence",
        _evidence_since("ledger_in_flight", "guarded", "send_receipt"),
    ),
    "guarded_send_begun_in_the_journal": Fault(
        "serving",
        "guarded_send_begun_since_the_fence",
        _journal_evidence(sends={"exempt": 1, "guarded": 1}),
    ),
    "community_grant_in_the_journal": Fault(
        "serving",
        "community_grant_journalled_since_the_fence",
        _journal_evidence(community_grants=1),
    ),
    # a grant is the owner's approved activation or nothing, in either publication mode
    "community_grant_in_the_journal_in_signed_mode": Fault(
        "serving",
        "community_grant_journalled_since_the_fence",
        _both(_signed_publication, _journal_evidence(community_grants=1)),
    ),
    "effect_evidence_missing": Fault(
        "serving",
        "effect_evidence_unreadable",
        _serving_since(lambda since: since.pop("evidence")),
    ),
    "effect_evidence_misshapen": Fault(
        "serving",
        "effect_evidence_unreadable",
        _serving_since(lambda since: since["evidence"].pop("ledger_in_flight")),
    ),
    "effect_evidence_baseline_missing": Fault(
        "fenced",
        "effect_evidence_baseline_unreadable",
        _readback("readback-effects.json", lambda e: e.pop("evidence")),
    ),
    "effect_evidence_baseline_too_large": Fault(
        "fenced",
        "effect_evidence_baseline_too_large",
        _readback(
            "readback-effects.json",
            lambda e: e["evidence"]["retries"].update(too_many=True),
        ),
    ),
    "new_uncertain_effect": Fault(
        "serving",
        "a_new_uncertain_effect",
        _effects_serving(
            lambda e: e["uncertain"]["sets"].update(envelope_attempt=["6" * 16])
        ),
    ),
    "uncertain_effect_swapped": Fault(
        "serving",
        "a_new_uncertain_effect",
        _both(
            _evidence(
                accepted_uncertain={"count": 1, "ref": "reconciliation:synthetic-0001"}
            ),
            _readback(
                "readback-effects.json",
                lambda e: e["uncertain"]["sets"].update(ledger=["7" * 16]),
            ),
            _effects_serving(
                lambda e: e["uncertain"]["sets"].update(ledger=["8" * 16])
            ),
        ),
    ),
    # the release manifest: refused before the pending record, the fence or any stand-in call
    "manifest_digest_mismatch": Fault(
        "manifest", "manifest_differs_from_the_supplied_digest", None, _wrong_digest
    ),
    "manifest_digest_not_supplied": Fault(
        "manifest", "digest_not_supplied", None, _no_digest
    ),
    "release_program_tampered": Fault(
        "manifest", "apply.sh_differs_from_the_manifest", None, _tamper("apply.sh")
    ),
    "evidence_tampered": Fault(
        "manifest",
        "rollout-evidence.json_differs_from_the_manifest",
        None,
        _tamper_evidence,
    ),
    "unlisted_manifest_entry": Fault(
        "manifest", "manifest_names_differ_from_the_required_inputs", None, _extra_entry
    ),
    "generic_success_readback": Fault(
        "manifest", "readback_is_not_the_reviewed_program", None, _stand_in_readback
    ),
    "release_directory_writable": Fault(
        "manifest", "input_not_protected", None, _open_release
    ),
    "adapter_tampered": Fault(
        "manifest",
        "adapters/lib.sh_differs_from_the_manifest",
        None,
        _tamper_file(lambda w: w.adapters / "lib.sh"),
    ),
    "adapter_stack_tampered": Fault(
        "manifest",
        "adapters/stack.sh_differs_from_the_manifest",
        None,
        _tamper_file(lambda w: w.adapters / "stack.sh"),
    ),
    "adapter_predeploy_tampered": Fault(
        "manifest",
        "adapters/predeploy.sh_differs_from_the_manifest",
        None,
        _tamper_file(lambda w: w.adapters / "predeploy.sh"),
    ),
    "adapter_receipts_checker_tampered": Fault(
        "manifest",
        "adapters/health_receipts.py_differs_from_the_manifest",
        None,
        _tamper_file(lambda w: w.adapters / "health_receipts.py"),
    ),
    "reviewed_code_tampered": Fault(
        "manifest",
        "config/release.py_differs_from_the_manifest",
        None,
        _tamper_file(lambda w: w.config / "release.py"),
    ),
    "reviewed_readback_beside_the_script_differs": Fault(
        "manifest",
        "readback_is_not_the_reviewed_program",
        None,
        _tamper_file(lambda w: w.production / "check-rollout"),
    ),
    "manifest_omits_an_adapter": Fault(
        "manifest",
        "manifest_names_differ_from_the_required_inputs",
        None,
        _omit_adapter,
    ),
    "adapter_directory_ancestor_writable": Fault(
        "manifest", "input_not_protected", None, _open_ancestor
    ),
    "rehearsal_seam_misused": Fault(
        "manifest", "rehearsal_not_permitted", None, _wrong_rehearsal_seam
    ),
    # the private tree must be a closed directory of this process's owner directly inside the pinned base
    "private_tree_outside_the_pinned_base": Fault(
        "manifest",
        "private_directory_not_pinned",
        None,
        _mktemp_shim(
            'dir=$(/usr/bin/mktemp -d -p "$ROLLOUT_HOST"); chmod 700 "$dir"; echo "$dir"'
        ),
    ),
    "private_tree_open_to_others": Fault(
        "manifest",
        "private_directory_not_pinned",
        None,
        _mktemp_shim('dir=$(/usr/bin/mktemp "$@"); chmod 755 "$dir"; echo "$dir"'),
    ),
    "private_tree_missing": Fault(
        "manifest",
        "private_directory_missing",
        None,
        _mktemp_shim('echo "$ROLLOUT_HOST/never-made"'),
    ),
    # the seam also requires the estate state directory and the Compose definition to belong to the rehearsal host
    "rehearsal_state_dir_outside_the_host": Fault(
        "manifest", "rehearsal_not_permitted", None, _outside_state_dir
    ),
    "rehearsal_compose_file_outside_the_host": Fault(
        "manifest", "rehearsal_not_permitted", None, _outside_compose_file
    ),
    **(
        {}
        if os.geteuid()
        == 0  # root's own files are root's: the rule cannot be failed from here
        else {
            "inputs_not_owned_by_root": Fault(
                "manifest", "input_not_protected", None, _no_rehearsal_seam
            )
        }
    ),
    # a program swapped in the release directory after the run began is caught when the apply hook authenticates anew
    "swapped_after_verification": Fault(
        "reverify", "apply.sh_differs_from_the_manifest"
    ),
}
STAGES = ("preflight", "fenced", "migrate", "before-start", "apply", "serving")
STAGE_NAMES = {
    "preflight": "preflight",
    "fenced": "fenced",
    "migrate": "migrated",
    "before-start": "before-start",
    "serving": "serving",
}


def judge(world, fault):
    """Run one fault and return what is wrong with the outcome (an empty list is the required behaviour)."""
    spec = FAULTS[fault]
    result = world.run_fault(fault)
    events = result.events
    problems = []
    if result.returncode == 0:
        problems.append("the rollout succeeded")
    migrated_any = (
        spec.reaches in ("migrate", "before-start", "apply", "serving", "reverify")
        and fault != "before_commit"
    )
    if (world.state / "first-migration").exists() != migrated_any:
        problems.append(
            "the first migration ran when it must not have, or did not when it must have"
        )
    if f"apply:{PREVIOUS}" in events or "receipt" in events:
        problems.append(
            "the previous image was asked to start, or a receipt was written"
        )
    if any(event.startswith("tampered") for event in events):
        problems.append("a program swapped in after verification was executed")
    hold, pending = world.wrapper / "HOLD", world.wrapper / "production-transition"
    if spec.reaches == "manifest":
        if events or hold.exists() or pending.exists():
            problems.append("a refused manifest touched the stack or the estate")
    else:
        if not hold.exists():
            problems.append("no HOLD")
        if not pending.exists() or pending.read_text().splitlines() != [
            DEPLOY_ID,
            REVISION,
            TARGET,
        ]:
            problems.append("pending record missing or changed")
        last_stop = bool(events) and events[-1] == "stop"
        expected = {
            "preflight": events == [],
            "fenced": events == ["stop", "stop"],
            "migrate": "predeploy" in events
            and last_stop
            and "revert-request" not in events,
            "before-start": "predeploy" in events
            and "revert-request" in events
            and last_stop,
            "apply": f"apply:{TARGET}" in events
            and "revert-request" in events
            and last_stop,
            "serving": "smoke" in events
            and "revert-request" not in events
            and last_stop,
            # the apply hook authenticated the release anew and refused: the target was never switched in
            "reverify": "predeploy" in events
            and "revert-request" in events
            and f"apply:{TARGET}" not in events
            and last_stop,
        }[spec.reaches]
        if not expected:
            problems.append(
                f"unexpected events for a fault at {spec.reaches}: {events}"
            )
        if (
            spec.reaches
            in ("preflight", "fenced", "migrate", "before-start", "reverify")
            and f"apply:{TARGET}" in events
        ):
            problems.append("the target was switched in")
        if spec.reaches in ("preflight", "fenced") and "predeploy" in events:
            problems.append("a migration ran before the fence was proven")
    if spec.code:
        marker = (
            "release manifest: "
            if spec.reaches in ("manifest", "reverify")
            else f"check-rollout: {STAGE_NAMES.get(spec.reaches, '')} refused:"
        )
        if marker not in result.stderr or spec.code not in result.stderr:
            problems.append(f"expected refusal {spec.code!r} not printed")
    before = list(events)
    again = world.run("none")
    if again.returncode == 0 or again.events != before:
        problems.append("a second run was not refused outright")
    return problems


def _approved_activation(w):
    w.evidence["activations_approved"] = {"CATALYST_ROUTINE_ADVANCE_ACTIVATION": 1}
    w.change(
        "readback-fence.json",
        lambda f: f["activations"].update(CATALYST_ROUTINE_ADVANCE_ACTIVATION=1),
    )


def _accepted_uncertain(w):
    w.evidence["accepted_uncertain"] = {
        "count": 2,
        "ref": "reconciliation:synthetic-0001",
    }
    for name in ("readback-effects.json", "readback-effects.serving.json"):
        w.change(
            name, lambda e: e["uncertain"]["sets"].update(ledger=["1" * 16, "2" * 16])
        )


def _allowed_anomaly(w):
    w.evidence["anomaly_allow_list"] = ["queue.paused_due"]
    w.change(
        "readback-serving.serving.json",
        lambda s: s.update(anomalies=["queue.paused_due"]),
    )


def _signed_guarded_completion(w):
    """In signed mode the guard decides on receipts, so a guarded effect completing after the start is its own work."""
    _signed_publication(w)
    w.change(
        "readback-effects.serving.json",
        lambda e: e["since"]["ledger"]["done"]["guarded"].update(send_message=2),
    )


def _v2_records_guarded_completion(w):
    """9kg.111.1: fail-closed with the owner's V2-records mode approved and running. The guard clears V2-native cases on
    V2's own records, so guarded completions and evidence after the start are its own work: reported, not refused."""
    w.evidence["activations_approved"] = {
        "CATALYST_ONBOARDING_HISTORY_MODE": "v2_records"
    }
    w.change(
        "readback-fence.json",
        lambda f: f["modes"].update(CATALYST_ONBOARDING_HISTORY_MODE="v2_records"),
    )

    def cleared(e):
        e["since"]["ledger"]["done"]["guarded"].update(send_verification=2)
        e["since"]["evidence"]["outbound_message"]["guarded"]["send_verification"] = 2
        e["since"]["evidence"]["journal"].update(sends={"exempt": 0, "guarded": 2})

    w.change("readback-effects.serving.json", cleared)


def _socket_volume_above_publication(w):
    """9kg.116: production mounts a named volume at /run/catalyst (the web socket) in web and the proxy, a parent of the
    publication directory. Fail-closed accepts it while the readback in web finds no publication directory."""
    for service in ("web", "proxy"):
        _add_mount(
            service, "/run/catalyst", type="volume", source="socket", read_only=False
        )(w)


def _signed_guarded_evidence(w):
    """In signed mode every kind of guarded evidence is the guard's own work after a receipt: reported, not refused."""
    _signed_publication(w)

    def leaked(since):
        evidence = since["evidence"]
        for source, label in (
            ("outbound_message", "send_message"),
            ("envelope_attempt", "create"),
            ("countersign_claim", "claim"),
            ("provisioning_attempt", "create"),
            ("credential_setup", "advanced"),
            ("ledger_in_flight", "send_receipt"),
        ):
            evidence[source]["guarded"][label] = 1
        evidence["journal"].update(sends={"exempt": 1, "guarded": 2})

    w.change("readback-effects.serving.json", lambda e: leaked(e["since"]))


def _evidence_that_is_allowed(w):
    """Fail-closed, and everything that is not a leaked guarded effect: an identity confirmation and the withdrawal
    confirmation (exempt), a cancelled envelope and an orphan match, a mailbox read, a credential series only opened,
    a guarded row running under a live lease (the guard's own first pass) and the journal's restrictive entries."""

    def allowed(since):
        evidence = since["evidence"]
        evidence["outbound_message"]["exempt"].update(
            {"provision_withdraw_send": 1, "send_message.identity_confirmation": 2}
        )
        evidence["envelope_attempt"]["allowed"].update(cancel=1, orphan_found=1)
        evidence["provisioning_attempt"]["allowed"].update(read=3)
        evidence["credential_setup"]["allowed"].update(opened=2)
        evidence["ledger_in_flight"]["exempt"].update(provision_withdraw_send=1)
        evidence["ledger_running_live"]["guarded"].update(send_verification=1)
        since["journal"]["new_kinds"].update(
            access_revocation=1, community_effect=1, mail_erasure_effect=1
        )

    w.change("readback-effects.serving.json", lambda e: allowed(e["since"]))


def _approved_community_grant(w):
    """The owner approved community grants for this release: the fence shows the switch on, and a grant in the journal
    is the approved activation's own work, in either publication mode."""
    w.evidence["activations_approved"] = {"CATALYST_COMMUNITY_GRANTS_ENABLED": True}
    w.change(
        "readback-fence.json",
        lambda f: f["switches"].update(CATALYST_COMMUNITY_GRANTS_ENABLED=True),
    )
    w.change(
        "readback-effects.serving.json",
        lambda e: e["since"]["evidence"]["journal"].update(community_grants=2),
    )


def _hostile_tmpdir(w):
    """TMPDIR points at a directory the caller controls; the private tree must not be made there (L1)."""
    hostile = w.root / "hostile-tmp"
    hostile.mkdir()
    w.env["TMPDIR"] = str(hostile)


def _empty_journal_at_the_fence(w):
    """Nothing was ever journalled before the fence: it is fenced at the genesis hash with no identity, and the serving
    release's first entry writes the journal's genesis (M2). No restore can name such a journal, so this first release
    runs under the owner's recorded exception."""
    _drill_exception(w, stale=False)
    w.change(
        "readback-effects.json",
        lambda e: e["journal"].update(seq=0, hash="0" * 64, id=""),
    )
    w.change(
        "readback-effects.serving.json",
        lambda e: (
            e["journal"].update(seq=2, id="journal-synthetic-0001"),
            e["since"]["journal"].update(new_kinds={"genesis": 1, "send_begun": 1}),
        ),
    )


def _staff_journal_kinds(w):
    """The entries staff write on the live web and the allowed handlers write are legitimate in the window (B2)."""
    w.change(
        "readback-effects.serving.json",
        lambda e: e["since"]["journal"]["new_kinds"].update(
            question_withdrawn=1,
            uncertain_send_decided=1,
            reply_link_outcome=2,
            access_revocation=1,
            application_closed=1,
            community_revoked=1,
            community_effect=1,
            mail_erasure_effect=1,
            erasure_intent=1,
            erasure_complete=1,
            erasure_handoff=1,
            erasure_letters=1,
        ),
    )


def _swap_after_verification(w):
    w.env["SWAP_SMOKE"] = (
        "1"  # the apply program swaps smoke.sh in the release directory; the run's copy is verified
    )


# Each of these must complete: the refusals above are only meaningful if the same checks pass on the approved facts.
CONTROLS = {
    "none": None,
    "signed_publication": _signed_publication,
    "restore_drill_exception_accepted": _drill_exception,
    "restore_drill_receipt_present_with_an_exception": lambda w: _drill_exception(
        w, stale=False
    ),
    "restore_drill_exception_rerun_by_the_same_deploy": lambda w: _drill_exception_uses(
        w, {w.evidence["restore_drill_ref"]: DEPLOY_ID}
    ),
    "approved_activation": _approved_activation,
    "accepted_uncertain_reconciliation": _accepted_uncertain,
    "allow_listed_anomaly": _allowed_anomaly,
    "signed_guarded_completion": _signed_guarded_completion,
    "socket_volume_above_publication_in_fail_closed": _socket_volume_above_publication,
    "v2_records_guarded_completion_in_fail_closed": _v2_records_guarded_completion,
    "signed_guarded_effect_evidence": _signed_guarded_evidence,
    "fail_closed_evidence_that_is_allowed": _evidence_that_is_allowed,
    "approved_community_grant": _approved_community_grant,
    "approved_community_grant_signed": lambda w: (
        _signed_publication(w),
        _approved_community_grant(w),
    ),
    "swap_after_verification_is_ignored": _swap_after_verification,
    "private_tree_ignores_tmpdir": _hostile_tmpdir,
    "empty_journal_gains_genesis": _empty_journal_at_the_fence,
    "staff_and_allowed_journal_entries": _staff_journal_kinds,
    # dy7.16.5: only the release's services are judged; the other services of the real six-service stack are not.
    "other_services_run_other_images": _other_services_run_other_images,
    "image_references_in_every_form": _image_forms,
}


def control(world, variant="none"):
    if CONTROLS[variant]:
        CONTROLS[variant](world)
    world.prepare("none")
    result = world.run("none")
    problems = []
    if result.returncode != 0:
        problems.append(f"the positive control failed: {result.stderr.strip()[-300:]}")
    if [
        line for line in result.stdout.splitlines() if line.startswith("check-rollout:")
    ] != [
        f"check-rollout: {stage} ok"
        for stage in ("preflight", "fenced", "migrated", "before-start", "serving")
    ]:
        problems.append("the five stages did not all run, in order")
    if (world.wrapper / "HOLD").exists() or (
        world.wrapper / "production-transition"
    ).exists():
        problems.append("a completed release left a hold or a pending record")
    if (world.state / "current-image").read_text().strip() != TARGET:
        problems.append("the pointer is not the target")
    if "tampered-smoke" in result.events:
        problems.append("a program swapped in after verification was executed")
    if (
        variant == "swap_after_verification_is_ignored"
        and b"tampered-smoke" not in (world.release / "smoke.sh").read_bytes()
    ):
        problems.append("the swap never happened, so the control proves nothing")
    if variant == "private_tree_ignores_tmpdir" and any(
        (world.root / "hostile-tmp").iterdir()
    ):
        problems.append("the private tree was made where TMPDIR points")
    if "observed completed since the fence" not in result.stdout:
        problems.append("the per-kind deltas were not reported")
    sibling = world.host / "receipt-sibling"
    if not sibling.exists() or sibling.read_text().split() != ["smoke_beside_receipt"]:
        problems.append(
            "the private tree did not carry an executable smoke.sh beside receipt.sh at the receipt phase"
        )
    return problems, result


def rehearse(name):
    """One case in its own synthetic host: (name, the problems found)."""
    with tempfile.TemporaryDirectory(
        prefix="rollout-rehearsal-", dir=host_base()
    ) as root:
        world = World(root)
        return name, (
            control(world, name)[0] if name in CONTROLS else judge(world, name)
        )


def run_all(names=None, jobs=4):
    """Every case (or `names`), `jobs` at a time: each is its own subprocess tree in its own directory."""
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        return dict(pool.map(rehearse, names or [*CONTROLS, *FAULTS]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--fault",
        choices=[*CONTROLS, *FAULTS],
        help="rehearse one case (default: every control and fault)",
    )
    parser.add_argument(
        "--jobs", type=int, default=4, help="cases run at once (default 4)"
    )
    options = parser.parse_args(argv)
    results = run_all([options.fault] if options.fault else None, options.jobs)
    failures = 0
    for name, problems in results.items():
        print(
            ("FAIL " if problems else "PASS ")
            + name
            + "".join(f"\n    {p}" for p in problems)
        )
        failures += bool(problems)
    print(
        f"{'FAIL' if failures else 'PASS'}: {failures} of {len(results)} rehearsals did not hold"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
