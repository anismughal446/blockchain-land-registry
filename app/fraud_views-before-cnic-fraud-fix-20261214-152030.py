from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import render

from app import models

ROLES = ("Auditor", "FBR Officer")
CNIC_THRESHOLD = 5


def _allowed(user):
    return user.is_superuser or user.groups.filter(name__in=ROLES).exists()


@login_required
def fraud_alerts(request):
    if not _allowed(request.user):
        return HttpResponse("403 Forbidden", status=403)
    from app.views import _active_transfer_restriction_for_land

    many = list(
        models.Land.objects.exclude(user__cnic="")
        .values("user__cnic").annotate(n=Count("id"))
        .filter(n__gte=CNIC_THRESHOLD).order_by("-n"))

    open_offers = (models.Request.objects.filter(status=False)
                   .select_related("land", "sender"))
    mortgaged, court = [], []
    for o in open_offers:
        if models.Mortgage.objects.filter(land=o.land, status="active").exists():
            mortgaged.append(o)
        if _active_transfer_restriction_for_land(o.land):
            court.append(o)

    under = (models.TaxAssessment.objects.filter(undervalued=True)
             .select_related("land", "request__sender").order_by("-created_at")[:20])
    return render(request, "dash/fraud-alerts.html", {
        "many": many, "mortgaged": mortgaged, "court": court,
        "under": under, "threshold": CNIC_THRESHOLD,
        "total": len(many) + len(mortgaged) + len(court) + len(under),
    })
