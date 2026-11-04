from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import render

from app import models

ROLES = (
    "Government Officer", "Land Registrar", "Fard Officer",
    "Auditor", "Tehsildar", "FBR Officer",
)


@login_required
def tax_analytics(request):
    from app.views import user_has_government_role

    if not (request.user.is_superuser
            or user_has_government_role(request.user, *ROLES)):
        return HttpResponse("403 Forbidden", status=403)

    qs = models.TaxAssessment.objects.all()
    t = qs.aggregate(
        n=Count("id"),
        assessed=Sum("assessed_value"),
        seller=Sum("total_seller_tax"),
        buyer=Sum("total_buyer_tax"),
        under=Count("id", filter=Q(undervalued=True)),
        paid=Count("id", filter=Q(paid=True)),
    )
    zero = Decimal("0")
    revenue = (t["seller"] or zero) + (t["buyer"] or zero)

    alerts = list(
        qs.filter(undervalued=True)
        .select_related("land", "request__sender")
        .order_by("-created_at")[:10]
    )
    for a in alerts:
        a.gap = a.fbr_value - a.declared_value
        a.gap_pct = (
            round(a.gap / a.fbr_value * 100) if a.fbr_value else 0
        )

    rows = (
        qs.values("land__area_name")
        .annotate(n=Count("id"), s=Sum("total_seller_tax"),
                  b=Sum("total_buyer_tax"))
        .order_by("land__area_name")
    )
    areas = [{
        "name": r["land__area_name"] or "Unspecified",
        "n": r["n"],
        "tax": (r["s"] or zero) + (r["b"] or zero),
    } for r in rows]
    top = max([x["tax"] for x in areas], default=zero)
    for x in areas:
        x["pct"] = int(x["tax"] / top * 100) if top else 0
    areas.sort(key=lambda x: x["tax"], reverse=True)

    return render(request, "dash/tax-analytics.html", {
        "totals": t,
        "revenue": revenue,
        "alerts": alerts,
        "areas": areas,
        "under_pct": round(t["under"] / t["n"] * 100) if t["n"] else 0,
    })
