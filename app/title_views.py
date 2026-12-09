from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render

from app import models


@login_required
def land_chain_of_title(request, pk):
    land = get_object_or_404(
        models.Land.objects.select_related("user"), pk=pk
    )

    # Owner can always see it; others only for verified listed land.
    if land.user_id != request.user.id and not (land.verfy and land.for_sell):
        if not request.user.is_superuser:
            return HttpResponse("403 Forbidden", status=403)

    history = list(
        models.LandTransferHistory.objects
        .filter(land=land)
        .select_related("previous_owner", "new_owner")
        .order_by("created_at", "pk")
    )

    first_owner = history[0].previous_owner if history else land.user
    timeline = [{
        "kind": "registered",
        "owner": first_owner,
        "date": land.created_at,
        "tx": "",
    }]
    for h in history:
        timeline.append({
            "kind": "transfer",
            "owner": h.new_owner,
            "from_owner": h.previous_owner,
            "date": h.created_at,
            "tx": h.transaction_hash,
        })

    restriction = None
    try:
        from app.views import _active_transfer_restriction_for_land
        restriction = _active_transfer_restriction_for_land(land)
    except Exception:
        restriction = None

    from app.mortgage import active_mortgage
    mortgage = active_mortgage(land)

    fards = models.Fard.objects.filter(land=land)
    tax = (
        models.TaxAssessment.objects
        .filter(land=land).order_by("-created_at").first()
    )

    return render(request, "user/chain-of-title.html", {
        "land": land,
        "timeline": timeline,
        "owner_count": len(timeline),
        "restriction": restriction,
        "mortgage": mortgage,
        "fard_count": fards.count(),
        "tax": tax,
    })
