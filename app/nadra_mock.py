from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from app import models


@login_required
@require_POST
def nadra_mock_verify(request):
    """DEMO ONLY: simulates a NADRA CNIC and fingerprint check.

    No biometric data is read or stored. Real use needs the official
    NADRA/PLRA integration.
    """
    if not getattr(settings, "NADRA_MOCK_ENABLED", settings.DEBUG):
        return HttpResponse("NADRA mock is disabled.", status=403)

    v = get_object_or_404(
        models.IdentityVerification,
        pk=request.POST.get("verification_id"),
        user=request.user,
    )
    if v.consent_recorded_at is None:
        messages.error(request, "Record consent first.")
        return redirect("identity-verification")

    v.cnic_status = "verified"
    v.biometric_status = "verified"
    v.save(update_fields=["cnic_status", "biometric_status", "updated_at"])
    messages.success(request, "NADRA check simulated: CNIC and fingerprint verified (demo).")
    return redirect("identity-verification")
