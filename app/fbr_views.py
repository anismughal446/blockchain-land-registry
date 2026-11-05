from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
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
    land = models.Land.objects.filter(
        pk=request.POST.get("land_id"), verfy=True).first()
    action = request.POST.get("action")
    if not land or action not in ("clear", "flag"):
        messages.error(request, "Invalid request.")
        return
    try:
        dues = Decimal(request.POST.get("dues") or "0")
    except InvalidOperation:
        dues = Decimal("0")
    if action == "flag" and dues <= 0:
        messages.error(request, "Enter the pending dues amount.")
        return
    models.FbrClearance.objects.update_or_create(
        land=land,
        defaults={
            "status": "clear" if action == "clear" else "flagged",
            "dues_amount": Decimal("0") if action == "clear" else dues,
            "remarks": (request.POST.get("remarks") or "")[:255],
            "reviewed_by": request.user,
            "reviewed_at": timezone.now(),
        },
    )
    if action == "flag" and land.for_sell:
        land.for_sell = False
        land.save(update_fields=["for_sell", "updated_at"])
    messages.success(request, "FBR status updated.")
