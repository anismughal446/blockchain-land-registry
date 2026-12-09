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
    """Return the participant role if valid provider-backed verification is absent.

    A demo/mock status is never accepted as official identity verification.
    """
    if not getattr(settings, "NADRA_ENFORCE", False):
        return None

    participants = (
        ("buyer", land_request.sender_id),
        ("seller", land_request.land.user_id),
    )

    for role, participant_id in participants:
        verification = models.IdentityVerification.objects.filter(
            transfer_request=land_request,
            user_id=participant_id,
            role=role,
        ).first()

        if not verification:
            return role

        if not (
            verification.consent_recorded_at
            and verification.cnic_status == "verified"
            and verification.biometric_status == "verified"
            and verification.fee_status == "paid"
            and verification.fee_payment_reference
            and verification.identity_provider_reference
            and verification.verified_at
            and verification.expires_at
            and verification.expires_at > timezone.now()
        ):
            return role

    return None
