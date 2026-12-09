from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render

from app import models


def _step(label, state, note=""):
    return {"label": label, "state": state, "note": note}


def _steps(r):
    ids = {v.role: v for v in r.identity_verifications.all()}
    nadra_ok = all(
        v and v.cnic_status == "verified" and v.biometric_status == "verified"
        for v in (ids.get("buyer"), ids.get("seller")))
    ta = models.TaxAssessment.objects.filter(request=r).first()
    steps = [_step("Offer sent", "done", "PKR %s" % r.amount)]
    if r.offer_reject:
        steps.append(_step("Seller decision", "blocked", "Offer rejected"))
        return steps
    steps.append(_step("Seller accepted", "done" if r.offer_accept else "pending"))
    steps.append(_step("NADRA verification (buyer and seller)",
                       "done" if nadra_ok else "pending"))
    if ta is None:
        steps.append(_step("Tax PSID", "pending", "Not assessed yet"))
    else:
        steps.append(_step("Tax PSID " + ta.psid,
                           "done" if ta.paid else "pending",
                           "Undervalued vs FBR" if ta.undervalued else ""))
    steps.append(_step("Payment on blockchain", "done" if r.payment else "pending"))
    steps.append(_step("Ownership transferred",
                       "done" if r.inspector_approval else "pending"))
    return steps


@login_required
def offer_status(request):
    user = request.user
    offers = (models.Request.objects
              .filter(Q(sender=user) | Q(land__user=user))
              .select_related("land", "sender")
              .prefetch_related("identity_verifications")
              .order_by("-created_at"))
    rows = [{"offer": o, "steps": _steps(o),
             "role": "Buyer" if o.sender_id == user.id else "Seller"}
            for o in offers]
    return render(request, "user/offer-status.html", {"rows": rows})
