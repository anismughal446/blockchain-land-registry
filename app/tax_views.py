from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.views.generic import ListView

from app import models
from app.tax import record_tax_assessment_audit


class UserTaxAssessments(LoginRequiredMixin, ListView):
    template_name = "user/tax-assessments.html"
    context_object_name = "assessments"

    def get_queryset(self):
        user = self.request.user
        return (
            models.TaxAssessment.objects
            .filter(Q(request__sender=user) | Q(land__user=user))
            .select_related("request", "request__sender", "land")
            .order_by("-created_at")
        )


from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST


@login_required
@require_POST
def pay_tax_assessment(request, pk):
    """DEMO ONLY: marks a PSID as paid. No real payment happens."""
    user = request.user
    with transaction.atomic():
        a = get_object_or_404(
            models.TaxAssessment.objects.select_for_update(), pk=pk
        )
        if user.id not in (a.request.sender_id, a.land.user_id):
            return redirect("tax-assessments")
        if a.paid:
            messages.info(request, "This PSID is already paid.")
        else:
            a.paid = True
            a.paid_at = timezone.now()
            a.save(update_fields=["paid", "paid_at", "updated_at"])
            record_tax_assessment_audit(
                a,
                "paid",
                performed_by=user,
                previous_paid=False,
                new_paid=True,
                reason="Demo payment marked paid; no real payment was processed.",
            )
            messages.success(request, f"PSID {a.psid} paid (demo).")
    return redirect("tax-assessments")
