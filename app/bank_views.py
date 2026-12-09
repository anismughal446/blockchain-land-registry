import random
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from app import models
from app.mortgage import bank_name_for_user, is_bank_officer


@login_required
def bank_mortgages(request):
    if not is_bank_officer(request.user):
        return HttpResponse("403 Forbidden", status=403)

    is_bank_admin = request.user.is_superuser
    assigned_bank = bank_name_for_user(request.user)

    # Build the available bank list from admin-managed assignments and
    # existing mortgage records. Historical bank names remain selectable.
    bank_options = sorted(set(
        list(
            models.BankOfficerAssignment.objects.filter(is_active=True)
            .exclude(bank_name="")
            .values_list("bank_name", flat=True)
        ) + list(
            models.Mortgage.objects.exclude(bank_name="")
            .values_list("bank_name", flat=True)
        )
    ))

    if request.method == "POST":
        selected_bank = (request.POST.get("bank_filter") or "").strip()

        if not is_bank_admin:
            selected_bank = assigned_bank or ""
        elif selected_bank not in bank_options:
            selected_bank = ""

        action = request.POST.get("action")
        if action == "create":
            _create(request, assigned_bank, bank_options)
        elif action == "release":
            _release(request, assigned_bank, selected_bank)
        else:
            messages.error(request, "Invalid mortgage action.")

        url = reverse("bank-mortgages")
        if is_bank_admin and selected_bank:
            url += "?" + urlencode({"bank": selected_bank})
        return HttpResponseRedirect(url)

    selected_bank = ""
    if is_bank_admin:
        requested_bank = (request.GET.get("bank") or "").strip()
        if requested_bank in bank_options:
            selected_bank = requested_bank

    items = models.Mortgage.objects.select_related("land", "land__user")
    if not is_bank_admin:
        items = items.filter(bank_name=assigned_bank)
    elif selected_bank:
        items = items.filter(bank_name=selected_bank)

    return render(
        request,
        "dash/bank-mortgages.html",
        {
            "mortgages": items,
            "assigned_bank": assigned_bank,
            "is_bank_admin": is_bank_admin,
            "bank_options": bank_options,
            "selected_bank": selected_bank,
        },
    )


def _create(request, assigned_bank, bank_options):
    survey = (request.POST.get("survey_no") or "").strip()

    # Only System Admin may choose a bank. Bank officers are always
    # restricted to the bank in their active assignment.
    if request.user.is_superuser:
        bank = (request.POST.get("bank_name") or "").strip()
        if bank not in bank_options:
            messages.error(
                request,
                "Select a bank from the admin-managed bank list.",
            )
            return
    else:
        bank = assigned_bank or ""

    try:
        amount = Decimal(request.POST.get("loan_amount") or "0")
    except (InvalidOperation, ValueError, TypeError):
        amount = Decimal("0")

    if (
        not survey
        or not bank
        or not amount.is_finite()
        or amount <= 0
        or amount > Decimal("99999999999999.99")
        or amount.as_tuple().exponent < -2
    ):
        messages.error(request, "Valid survey number, bank and loan amount required.")
        return

    land = models.Land.objects.filter(survey_no=survey).first()
    if not land:
        messages.error(request, "Property survey number was not found.")
        return

    try:
        with transaction.atomic():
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

            mortgage = models.Mortgage.objects.create(
                land=locked_land,
                bank_name=bank,
                loan_amount=amount,
                created_by=request.user,
            )

        from app.chain_freeze import freeze_land
        freeze_result = freeze_land(land, "bank mortgage")

        audit_blockchain_result = (
            freeze_result if freeze_result is True or freeze_result is False
            else None
        )

        models.MortgageAuditLog.objects.create(
            mortgage=mortgage,
            land=land,
            performed_by=request.user,
            action="created",
            reason="Mortgage created by an authorized bank officer.",
            bank_name_snapshot=bank,
            loan_amount_snapshot=amount,
            previous_status="",
            new_status="active",
            blockchain_action="freeze",
            blockchain_result=audit_blockchain_result,
        )

        if freeze_result is False:
            messages.warning(
                request,
                "Mortgage was recorded, but blockchain freeze failed. "
                "Do not transfer this property until the chain freeze is reconciled.",
            )
        else:
            messages.success(request, f"Mortgage lock placed on {survey}.")

    except IntegrityError:
        messages.warning(request, "This land already has an active mortgage.")


def _release(request, assigned_bank, selected_bank=""):
    mortgages = models.Mortgage.objects.filter(status="active")

    if not request.user.is_superuser:
        mortgages = mortgages.filter(bank_name=assigned_bank)
    elif selected_bank:
        mortgages = mortgages.filter(bank_name=selected_bank)

    with transaction.atomic():
        mortgage = (
            mortgages.select_for_update()
            .filter(pk=request.POST.get("mortgage_id"))
            .first()
        )

        if not mortgage:
            messages.warning(request, "Active mortgage not found for the selected bank.")
            return

        mortgage.status = "released"
        mortgage.released_by = request.user
        mortgage.released_at = timezone.now()
        mortgage.noc_number = f"NOC-{mortgage.pk}-{random.randint(100000, 999999)}"
        mortgage.save()

    from app.chain_freeze import unfreeze_land
    unfreeze_result = unfreeze_land(mortgage.land)

    audit_blockchain_result = (
        unfreeze_result if unfreeze_result is True or unfreeze_result is False
        else None
    )

    models.MortgageAuditLog.objects.create(
        mortgage=mortgage,
        land=mortgage.land,
        performed_by=request.user,
        action="released",
        reason="Mortgage released by an authorized bank officer.",
        bank_name_snapshot=mortgage.bank_name,
        loan_amount_snapshot=mortgage.loan_amount,
        previous_status="active",
        new_status="released",
        noc_number_snapshot=mortgage.noc_number,
        released_at_snapshot=mortgage.released_at,
        blockchain_action="unfreeze",
        blockchain_result=audit_blockchain_result,
    )

    if unfreeze_result is False:
        messages.warning(
            request,
            "Mortgage was released in the database, but blockchain unfreeze failed. "
            "Reconciliation is required before treating the property as transferable.",
        )
    else:
        messages.success(request, f"Released. {mortgage.noc_number}")
