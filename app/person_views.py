import logging
import re

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render

from app import models

logger = logging.getLogger(__name__)
ROLES = ("Fard Officer", "Land Registrar", "Government Officer",
         "Auditor", "FBR Officer")


def _allowed(user):
    return user.is_superuser or user.groups.filter(name__in=ROLES).exists()


@login_required
def person_properties(request):
    if not _allowed(request.user):
        return HttpResponse("403 Forbidden", status=403)
    raw = (request.GET.get("cnic") or "").strip()
    ctx = {"raw": raw, "searched": bool(raw)}
    if raw:
        cnic = re.sub(r"\D", "", raw)
        if len(cnic) != 13:
            ctx["error"] = "CNIC must contain exactly 13 digits."
        else:
            lands = list(models.Land.objects.filter(user__cnic=cnic)
                         .select_related("user").order_by("id"))
            for l in lands:
                rec = models.OfficialLandRecord.objects.filter(land=l).first()
                l.official = rec
            ctx["lands"] = lands
            ctx["owners"] = sorted({l.user.username for l in lands})
            logger.info("CNIC property search by user_id=%s cnic_suffix=%s results=%s",
                        request.user.id, cnic[-4:], len(lands))
    return render(request, "dash/person-properties.html", ctx)
