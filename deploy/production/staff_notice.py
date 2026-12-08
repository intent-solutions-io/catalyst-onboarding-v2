#!/usr/bin/env python3
"""Deliver a single operator-approved internal reply-review notice using estate mail."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from uuid import UUID


def require(value):
    if not value:
        raise ValueError("staff notice precondition failed")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, record):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(json.dumps(record, sort_keys=True).encode())
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def protected(path, uid=0):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid == uid and not s.st_mode & 0o027)
        require(s.st_size <= 65536)
        return stream.read(65537)


def source_binding(item_ref, reviewer):
    """Run in a configured Django read-only source environment. Export one digest."""
    from django.contrib.auth import get_user_model
    from django.db import connection, transaction
    from correspondence.common import can
    from correspondence.models import InboundMessage, StaffItem
    from correspondence.staff_intervention import accepted_question, review_binding

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        user = get_user_model().objects.get(
            email__iexact=reviewer, is_active=True, is_staff=True
        )
        require(can(user, "confirm_question_outcome"))
        item = StaffItem.objects.select_related("application").get(
            public_id=item_ref, reason_code="reply_needs_review", status="open"
        )
        app = item.application
        require(app and app.stage == "awaiting_answers")
        kind, sep, ref = item.dedupe_key.partition(":")
        require(kind == "inbound" and sep)
        message = InboundMessage.objects.get(
            application=app, public_id=ref, identity_state="established"
        )
        links = list(
            message.question_links.select_related("question").order_by("question_id")
        )
        scope = review_binding(message, links, accepted_question(message), user)
        require(scope and scope["item"] == str(item.public_id))
        return digest(
            json.dumps(
                [scope, reviewer, str(app.updated_at)],
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        )


def deliver(config, item, state_dir, packet_dir, lookup, transport, now=time.time):
    """A durable intent before SMTP prevents a duplicate after an uncertain handoff."""
    require(str(UUID(item)) == item)
    route = config["reviewer"]
    require(re.fullmatch(r"[a-z0-9._+-]+@intentsolutions\.io", route))
    require(set(config["approved"]) >= {item})
    packet = config["approved"][item]
    out = state_dir / (item + ".json")
    fd = os.open(state_dir, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        require(st.st_uid == os.geteuid() and not st.st_mode & 0o077)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # A missing journal, including after loss or restore, never arms a send.
        previous = json.loads(protected(out, os.geteuid()))
        if previous["state"] != "ready":
            require(
                previous["state"]
                in ("accepted", "accepted_filing_pending", "uncertain")
            )
            return previous["state"]
        require(type(packet["expires"]) is int and now() < packet["expires"])
        approval = digest(
            json.dumps(packet, sort_keys=True, separators=(",", ":")).encode()
        )
        require(
            previous
            == {
                "state": "ready",
                "prior_effect": "verified_absent",
                "item": item,
                "reviewer": route,
                "approval": approval,
            }
        )
        bodies = {}
        for ext in ("txt", "html"):
            raw = protected(packet_dir / f"{item}.{ext}", config.get("packet_owner", 0))
            require(raw and digest(raw) == packet[ext])
            bodies[ext] = raw
        require(
            lookup(item, route) == packet["binding"]
            and re.fullmatch(r"[0-9a-f]{64}", packet["binding"])
        )
        require(
            0 < len(packet["subject"]) <= 200
            and all(c.isprintable() for c in packet["subject"])
        )
        intent = {
            "state": "uncertain",
            "attempted_at": int(now()),
            "binding": packet["binding"],
            "reviewer": route,
            "item": item,
            "text_digest": packet["txt"],
            "html_digest": packet["html"],
        }
        with tempfile.TemporaryDirectory(dir=state_dir) as tmp:
            frozen = Path(tmp)
            for ext, raw in bodies.items():
                (frozen / ext).write_bytes(raw)
            save(out, intent)
            result = transport(
                route, packet["subject"], frozen / "txt", frozen / "html"
            )
        require(result.returncode == 0)
        lines = result.stdout.splitlines()
        require("✓ Email sent via SMTP!" in lines and f"Accepted: {route}" in lines)
        ids = [
            line.removeprefix("Message ID: ")
            for line in lines
            if line.startswith("Message ID: ")
        ]
        require(len(ids) == 1 and re.fullmatch(r"<[^<>\s]+>", ids[0]))
        intent.update(
            state="accepted"
            if "✓ Copy filed to Sent folder" in lines
            else "accepted_filing_pending",
            message_id=ids[0],
        )
        save(out, intent)
        return intent["state"]
    finally:
        os.close(fd)


def read_route(base, uid=0):
    raw = protected(base / "route.json", uid)
    protected(base / "operator.pub", uid)
    protected(base / "route.sig", uid)
    # Pin the signed exact bytes; a root-owned public trust anchor belongs to
    # the existing enrolled operations signer, independently of the sender.
    subprocess.run(
        [
            "/usr/bin/openssl",
            "dgst",
            "-sha256",
            "-verify",
            str(base / "operator.pub"),
            "-signature",
            str(base / "route.sig"),
        ],
        input=raw,
        capture_output=True,
        check=True,
        timeout=5,
    )
    config = json.loads(raw)
    require(config["enabled"] is True)
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["binding", "notify"])
    parser.add_argument("item")
    args = parser.parse_args()
    require(str(UUID(args.item)) == args.item)
    base = Path("/etc/catalyst/staff-notice")
    config = read_route(base)
    if args.mode == "binding":
        import django

        django.setup()
        print(source_binding(args.item, config["reviewer"]))
        return

    def lookup(item, _reviewer):
        return subprocess.run(
            [str(base / "read-binding"), item],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        ).stdout.strip()

    def transport(route, subject, text, html):
        return subprocess.run(
            [
                "/usr/bin/node",
                str(base / "send-email.cjs"),
                "--to",
                route,
                "--subject",
                subject,
                "--body-file",
                str(text),
                "--html",
                str(html),
            ],
            cwd=base,
            env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LANG": "C.UTF-8"},
            capture_output=True,
            text=True,
            timeout=90,
        )

    result = deliver(
        config,
        args.item,
        Path("/var/lib/catalyst-staff-notice"),
        base / "packets",
        lookup,
        transport,
    )
    print("staff_notice." + result)
    if result != "accepted":
        raise SystemExit(2)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("staff_notice.failed", file=sys.stderr)
        raise SystemExit(2)
