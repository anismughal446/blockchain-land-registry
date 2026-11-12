from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.utils import timezone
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
    v.verified_at = timezone.now()
    v.save(update_fields=[
        "cnic_status", "biometric_status", "verified_at", "updated_at"])
    messages.success(request, "NADRA check simulated: CNIC and fingerprint verified (demo).")
    return redirect("identity-verification")


def identity_missing(land_request):
    """Return 'buyer'/'seller' if that side has no verified biometric check.

    Only enforced when settings.NADRA_ENFORCE is True (default False).
    """
    if not getattr(settings, "NADRA_ENFORCE", False):
        return None
    for role in ("buyer", "seller"):
        ok = models.IdentityVerification.objects.filter(
            transfer_request=land_request, role=role,
            cnic_status="verified", biometric_status="verified",
        ).exists()
        if not ok:
            return role
    return None
