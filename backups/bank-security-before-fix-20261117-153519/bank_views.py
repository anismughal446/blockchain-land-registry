import random
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from app import models
from app.mortgage import is_bank_officer


@login_required
def bank_mortgages(request):
    if not is_bank_officer(request.user):
        return HttpResponse("403 Forbidden", status=403)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            _create(request)
        elif action == "release":
            _release(request)
        return redirect("bank-mortgages")

    items = models.Mortgage.objects.select_related("land", "land__user")
    return render(request, "dash/bank-mortgages.html", {"mortgages": items})


def _create(request):
    survey = (request.POST.get("survey_no") or "").strip()
    bank = (request.POST.get("bank_name") or "").strip()[:100]
    try:
        amount = Decimal(request.POST.get("loan_amount") or "0")
    except InvalidOperation:
        amount = Decimal("0")
    land = models.Land.objects.filter(survey_no=survey).first()
    if not land or not bank or amount <= 0:
        messages.error(request, "Valid survey no, bank and loan amount required.")
        return

    try:
        with transaction.atomic():
            # Serialize mortgage creation with ownership transfer finalization.
            locked_land = models.Land.objects.select_for_update().get(pk=land.pk)

            if models.Mortgage.objects.filter(
                land=locked_land,
                status="active",
            ).exists():
                messages.warning(
                    request,
                    "This land already has an active mortgage.",
                )
                return

            models.Mortgage.objects.create(
                land=locked_land,
                bank_name=bank,
                loan_amount=amount,
                created_by=request.user,
            )

        from app.chain_freeze import freeze_land
        freeze_result = freeze_land(land, "bank mortgage")

        if freeze_result is False:
            messages.warning(
                request,
                "Mortgage was recorded, but blockchain freeze failed. "
                "Do not transfer this property until the chain freeze is reconciled.",
            )
        else:
            messages.success(
                request,
                f"Mortgage lock placed on {survey}.",
            )

    except IntegrityError:
        messages.warning(request, "This land already has an active mortgage.")


def _release(request):
    with transaction.atomic():
        m = (models.Mortgage.objects.select_for_update()
             .filter(pk=request.POST.get("mortgage_id"), status="active").first())
        if not m:
            messages.warning(request, "Active mortgage not found.")
            return
        m.status = "released"
        m.released_by = request.user
        m.released_at = timezone.now()
        m.noc_number = f"NOC-{m.pk}-{random.randint(100000, 999999)}"
        m.save()
    from app.chain_freeze import unfreeze_land
    unfreeze_land(m.land)
    messages.success(request, f"Released. {m.noc_number}")
