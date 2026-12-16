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
DEPLOY_ID = "test-release"
PUBLICATION = "/run/catalyst/onboarding-reconciliation"
RELEASE_INPUTS = (
    "check-rollout",
    "apply.sh",
    "smoke.sh",
    "deploy-wrapper.sh",
    "rollout-evidence.json",
)
ROLES = ("owner", "app", "retention", "backup", "fetcher", "source")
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
        running.write_text("")
        baseline = Path(os.environ["DW_STATE_DIR"]) / "rollout-baseline.json"
        if fault == "baseline_lost" and baseline.exists():
            baseline.unlink()
        if fault == "baseline_other_release" and baseline.exists():
            baseline.write_text(json.dumps({"identity": ["another", "release", "x"]}))
    elif rest[0] == "ps":
        lines = [line.split() for line in running.read_text().splitlines()]
        if "--format" in rest:
            sys.stdout.write("".join(f"{s} {i}\n" for s, i in lines))
        else:
            named = rest[rest.index("--services") + 1:]
            sys.stdout.write("".join(f"{s}\n" for s, _ in lines if s in named))
    elif rest[0] == "config":
        volumes = json.loads((host / "volumes.json").read_text())
        image = (host / "config_image").read_text().strip() if (host / "config_image").exists() else os.environ["CATALYST_IMAGE"]
        print(json.dumps({"services": {n: {"image": image, "volumes": volumes.get(n, [])} for n in ("web", "worker", "fetcher", "db")}}))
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
            section = rest[-1]
            served = host / f"readback-{section}.serving.json"
            show(served.name if rest[0] == "exec" and served.exists() else f"readback-{section}.json")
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
        self.state = self.root / "state"
        self.wrapper = self.state / "wrapper"
        self.release = self.root / "release"
        self.tools = self.root / "bin"
        self.host = self.root / "host"
        for path in (self.production, self.adapters, self.wrapper, self.release, self.tools, self.host,
                     self.root / "storage", self.root / "backups", self.root / "drills"):  # fmt: skip
            path.mkdir(parents=True)
        self.release.chmod(
            0o755
        )  # whatever the umask: the release directory is never writable by group or others
        self.events = self.state / "events"
        source = REPO / "deploy"
        for name in ("guarded-rollout.sh", "check-rollout"):
            shutil.copy2(source / "production" / name, self.production / name)
        for name in ("lib.sh", "stack.sh", "capture.sh", "health_receipts.py"):
            shutil.copy2(source / "staging" / "adapters" / name, self.adapters / name)
        (self.state / "current-image").write_text(PREVIOUS)
        (self.state / "forward-only.json").write_text("[]")
        self.events.touch()
        self.compose_file = self.root / "fixture.yaml"
        self.compose_file.write_text('{"name": "isolated-rollout"}\n')
        self._shims()
        self._fixtures()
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
        }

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
esac
""",
        )
        _script(self.adapters / "receipt.sh", 'echo receipt >> "$EVENTS"')
        _script(
            self.release / "apply.sh",
            r"""
echo "apply:$1" >> "$EVENTS"
for service in web worker; do
  echo "start:$service" >> "$EVENTS"
  [[ "$FAULT" != "${service}_failure" ]] || exit 13
done
fetcher="$1"
[[ "$FAULT" != running_old_image ]] || fetcher="$CATALYST_PREVIOUS_IMAGE"
printf 'web %s\nworker %s\nfetcher %s\n' "$1" "$1" "$fetcher" > "$ROLLOUT_HOST/running"
[[ "$FAULT" != two_workers ]] || echo "worker $1" >> "$ROLLOUT_HOST/running"
[[ "$FAULT" != two_fetchers ]] || echo "fetcher $1" >> "$ROLLOUT_HOST/running"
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
        host.joinpath("running").write_text(
            f"web {PREVIOUS}\nworker {PREVIOUS}\nfetcher {PREVIOUS}\n"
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
            for n in ("web", "worker", "fetcher")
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
            },
            "pauses": 0, "restore_hold": False,
        }  # fmt: skip
        self.write_json("readback-fence.json", fence)
        activated = json.loads(json.dumps(fence))
        activated["activations"]["CATALYST_ROUTINE_ADVANCE_ACTIVATION"] = 1
        self.write_json("fence-activated.json", activated)
        ledger = {"rows": 100, "queued": 3, "running_live_lease": 0, "running_expired_lease": 0, "uncertain": 0,
                  "held": 2, "done": 80, "effectful_done": 40}  # fmt: skip
        journal = {"configured": True, "readable": True, "seq": 12, "hash": "e" * 64}
        self.write_json("readback-effects.json", {"ledger": ledger, "journal": journal})
        self.write_json(
            "readback-effects.serving.json",
            {"ledger": {**ledger, "rows": 101}, "journal": journal},
        )
        self.write_json("readback-roles.json", {
            "roles": {k: {"exists": True, "rolsuper": False, "rolcreaterole": False, "rolcreatedb": False,
                          "rolbypassrls": False, "rolreplication": False} for k in ROLES},
            "contract": {k: True for k in CONTRACT},
            "source": {"readable_tables": 12, "writable_tables": 0, "schema_create": False},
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

    def drill_receipt(self, days):
        (self.root / "drills" / "drill.json").write_text(json.dumps({
            "result": "pass", "commit": REVISION, "at": _stamp(_now() - timedelta(days=days)),
        }))  # fmt: skip

    # ---- the manifest -------------------------------------------------------------------------------------------
    def seal(self, extra=None, digest=True):
        (self.release / "rollout-evidence.json").write_text(
            json.dumps(self.evidence, sort_keys=True)
        )
        names = {
            "guarded-rollout.sh": self.production / "guarded-rollout.sh",
            **{n: self.release / n for n in RELEASE_INPUTS},
        }
        lines = [
            f"{_sha(path.read_bytes())}  {name}\n"
            for name, path in sorted(names.items())
        ]
        lines += extra or []
        manifest = self.release / "MANIFEST.sha256"
        manifest.write_text("".join(lines))
        manifest.chmod(0o640)
        for name in RELEASE_INPUTS:
            (self.release / name).chmod(
                0o640 if name == "rollout-evidence.json" else 0o750
            )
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
    "activation_unapproved": Fault(
        "preflight",
        "activation_differs_from_the_approved_set",
        _readback(
            "readback-fence.json",
            lambda f: f["activations"].update(CATALYST_ROUTINE_ADVANCE_ACTIVATION=1),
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
    # fenced
    "ledger_facts_missing": Fault(
        "fenced",
        "ledger_facts_unreadable",
        _readback("readback-effects.json", lambda e: e["ledger"].pop("rows")),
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
        _readback("readback-effects.json", lambda e: e["ledger"].update(uncertain=2)),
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
    "effect_completed": Fault(
        "serving",
        "an_applicant_effect_completed_since_the_fence",
        _effects_serving(lambda e: e["ledger"].update(effectful_done=41)),
    ),
    "journal_moved": Fault(
        "serving",
        "effect_journal_head_moved",
        _effects_serving(lambda e: e["journal"].update(seq=13, hash="f" * 64)),
    ),
    "ledger_shrank": Fault(
        "serving",
        "ledger_rows_disappeared",
        _effects_serving(lambda e: e["ledger"].update(rows=99)),
    ),
    "new_uncertain_effect": Fault(
        "serving",
        "a_new_uncertain_effect",
        _effects_serving(lambda e: e["ledger"].update(uncertain=1)),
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
        spec.reaches in ("migrate", "before-start", "apply", "serving")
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
        }[spec.reaches]
        if not expected:
            problems.append(
                f"unexpected events for a fault at {spec.reaches}: {events}"
            )
        if (
            spec.reaches in ("preflight", "fenced", "migrate", "before-start")
            and f"apply:{TARGET}" in events
        ):
            problems.append("the target was switched in")
        if spec.reaches in ("preflight", "fenced") and "predeploy" in events:
            problems.append("a migration ran before the fence was proven")
    if spec.code:
        marker = (
            "release manifest: "
            if spec.reaches == "manifest"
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
        w.change(name, lambda e: e["ledger"].update(uncertain=2))


def _allowed_anomaly(w):
    w.evidence["anomaly_allow_list"] = ["queue.paused_due"]
    w.change(
        "readback-serving.serving.json",
        lambda s: s.update(anomalies=["queue.paused_due"]),
    )


# Each of these must complete: the refusals above are only meaningful if the same checks pass on the approved facts.
CONTROLS = {
    "none": None,
    "signed_publication": _signed_publication,
    "approved_activation": _approved_activation,
    "accepted_uncertain_reconciliation": _accepted_uncertain,
    "allow_listed_anomaly": _allowed_anomaly,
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
    return problems, result


def rehearse(name):
    """One case in its own synthetic host: (name, the problems found)."""
    with tempfile.TemporaryDirectory(prefix="rollout-rehearsal-") as root:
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
