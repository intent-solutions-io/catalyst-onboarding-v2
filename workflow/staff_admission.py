"""Authenticated combined staff action spanning correspondence, qualification and the workflow ledger."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from assessments import decisions, owner_proposals, services
from correspondence.models import InboundMessage
from correspondence.staff_views import staff_page

from . import owner_execution


@require_http_methods(["GET", "POST"])
@staff_page("confirm_question_outcome")
def approved_admission(request, public_id):
    if not request.user.is_verified() or not decisions.can_decide(request.user):
        raise PermissionDenied
    message = get_object_or_404(
        InboundMessage.objects.select_related("application"), public_id=public_id
    )
    template = "correspondence/staff/approved_admission.html"
    try:
        proposal = owner_proposals.load(public_id)
        if proposal.get("signer") != str(request.user.pk):
            raise PermissionDenied
        if request.method == "POST":
            if (
                set(request.POST) - {"csrfmiddlewaretoken", "token"}
                or len(request.POST.getlist("token")) != 1
            ):
                return HttpResponseBadRequest("Invalid decision submission.")
            owner_execution.capture(
                message, request.user, proposal, request.POST["token"]
            )
            messages.success(
                request,
                "Decision recorded for execution. Check the original case for its agreement status.",
            )
            return redirect("correspondence_staff:reply", public_id=public_id)
        token = owner_execution.prepare(message, request.user, proposal)
    except services.Refused:
        return render(request, template, {"unavailable": True}, status=409)
    questions = [
        (link.question.text, proposal["outcomes"][str(link.question.public_id)])
        for link in message.question_links.select_related("question").order_by(
            "question_id"
        )
        if str(link.question.public_id) in proposal["outcomes"]
    ]
    return render(
        request,
        template,
        {
            "message": message,
            "token": token,
            "proposal": proposal,
            "questions": questions,
        },
    )
