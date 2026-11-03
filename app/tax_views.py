from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.views.generic import ListView

from app import models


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
