from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from app import models


def _allowed(user):
    return user.is_superuser or user.groups.filter(name="FBR Officer").exists()


@login_required
def fbr_clearance(request):
    if not _allowed(request.user):
        return HttpResponse("403 Forbidden", status=403)
    if request.method == "POST":
        _handle(request)
        return redirect("fbr-clearance")
    lands = (models.Land.objects.filter(verfy=True)
             .select_related("user", "fbr_clearance").order_by("-id"))
    return render(request, "dash/fbr-clearance.html", {"lands": lands})


def _handle(request):
    action = request.POST.get("action")

    if action not in ("clear", "flag"):
        messages.error(request, "Invalid request.")
        return

    if action == "flag":
        try:
            dues = Decimal(request.POST.get("dues") or "")
        except (InvalidOperation, ValueError, TypeError):
            messages.error(request, "Enter a valid pending dues amount.")
            return

        if (
            not dues.is_finite()
            or dues <= 0
            or dues > Decimal("99999999999999.99")
            or dues.as_tuple().exponent < -2
        ):
            messages.error(
                request,
                "Dues must be positive, finite, within the allowed limit, "
                "and have no more than 2 decimal places.",
            )
            return
    else:
        dues = Decimal("0.00")

    with transaction.atomic():
        land = (
            models.Land.objects.select_for_update()
            .filter(pk=request.POST.get("land_id"), verfy=True)
            .first()
        )

        if not land:
            messages.error(request, "Invalid request.")
            return

        clearance = (
            models.FbrClearance.objects.select_for_update()
            .select_related("reviewed_by")
            .filter(land=land)
            .first()
        )

        if clearance:
            audit_action = "updated"
            previous_status = clearance.status
            previous_dues = clearance.dues_amount
            previous_remarks = clearance.remarks
            previous_reviewer = (
                clearance.reviewed_by.username
                if clearance.reviewed_by_id else ""
            )
            previous_reviewed_at = clearance.reviewed_at
        else:
            audit_action = "created"
            previous_status = ""
            previous_dues = Decimal("0.00")
            previous_remarks = ""
            previous_reviewer = ""
            previous_reviewed_at = None

            clearance = models.FbrClearance(land=land)

        clearance.status = "clear" if action == "clear" else "flagged"
        clearance.dues_amount = (
            Decimal("0.00") if action == "clear" else dues
        )
        clearance.remarks = (request.POST.get("remarks") or "")[:255]
        clearance.reviewed_by = request.user
        clearance.reviewed_at = timezone.now()
        clearance.save()

        models.FbrClearanceAuditLog.objects.create(
            land=land,
            performed_by=request.user,
            action=audit_action,
            reason=(
                "FBR Officer recorded clearance."
                if audit_action == "created"
                else "FBR Officer updated clearance."
            ),
            previous_status=previous_status,
            new_status=clearance.status,
            previous_dues_amount=previous_dues,
            new_dues_amount=clearance.dues_amount,
            previous_remarks=previous_remarks,
            new_remarks=clearance.remarks,
            previous_reviewed_by_username=previous_reviewer,
            new_reviewed_by_username=request.user.username,
            previous_reviewed_at=previous_reviewed_at,
            new_reviewed_at=clearance.reviewed_at,
        )

        if action == "flag" and land.for_sell:
            land.for_sell = False
            land.save(update_fields=["for_sell", "updated_at"])

    messages.success(request, "FBR status updated.")
