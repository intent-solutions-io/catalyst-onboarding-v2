"""Applicant participation using only the confirmation actually delivered to the synthetic mailbox."""

from email import message_from_bytes, policy
import re
from django.test import Client
from correspondence.messages import message_id


def delivered_path(env, approved):
    for attempt in env.server.messages:
        parsed = message_from_bytes(attempt["data"], policy=policy.default)
        if (
            parsed["Message-ID"] == message_id(approved.send_ref)
            and str(parsed["To"]) == approved.recipient
        ):
            return re.search(
                r"(/confirm/action-[^\s/]+/)", parsed.get_body().get_content()
            ).group(1)
    raise AssertionError("No confirmation delivered for this message and recipient")


def confirm_delivered(env, approved):
    path = delivered_path(env, approved)
    client = Client(enforce_csrf_checks=True)
    assert client.get(path).status_code == 200
    assert (
        client.post(
            path, {"csrfmiddlewaretoken": client.cookies["csrftoken"].value}
        ).status_code
        == 200
    )
    assert (
        client.post(
            path, {"csrfmiddlewaretoken": client.cookies["csrftoken"].value}
        ).status_code
        == 410
    )


def approve_reading(env, application):
    from correspondence.models import ApprovedMessage, QuestionReplyLink

    assert QuestionReplyLink.objects.filter(
        question__application=application, state="pending"
    ).exists()
    proof = ApprovedMessage.objects.get(
        application=application, authorized_by="policy:reply_confirmation"
    )
    confirm_delivered(env, proof)
