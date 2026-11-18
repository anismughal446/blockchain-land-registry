import random
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

from app import models

TWO = Decimal("0.01")
SQFT_PER_MARLA = Decimal("272.25")  # Land.area is stored in square feet


def _money(value):
    return Decimal(value).quantize(TWO, rounding=ROUND_HALF_UP)


def get_active_tax_config():
    return (
        models.TaxRateConfig.objects
        .filter(is_active=True, effective_from__lte=timezone.now().date())
        .order_by("-effective_from")
        .first()
    )


def lookup_fbr_value(area_name, area_marla, property_type="residential"):
    """Return (fbr_value, rate_row), or (0, None) if no rate is found."""
    rate = (
        models.ValuationRate.objects
        .filter(
            is_active=True,
            property_type=property_type,
            area_name__iexact=area_name,
            effective_from__lte=timezone.now().date(),
        )
        .order_by("-effective_from")
        .first()
    )
    if not rate:
        return Decimal("0.00"), None
    return _money(rate.rate_per_marla * Decimal(area_marla)), rate


def calculate_property_tax(declared_value, fbr_value, config):
    declared_value = Decimal(declared_value)
    fbr_value = Decimal(fbr_value)

    # Tax is charged on the higher of declared and FBR value.
    assessed = max(declared_value, fbr_value)

    def pct(p):
        return _money(assessed * Decimal(p) / Decimal("100"))

    stamp = pct(config.stamp_duty_pct)
    cvt = pct(config.cvt_pct)
    seller_adv = pct(config.seller_advance_tax_pct)
    buyer_adv = pct(config.buyer_advance_tax_pct)
    reg_fee = pct(config.registration_fee_pct)

    return {
        "declared_value": _money(declared_value),
        "fbr_value": _money(fbr_value),
        "assessed_value": _money(assessed),
        "stamp_duty": stamp,
        "cvt": cvt,
        "seller_advance_tax": seller_adv,
        "buyer_advance_tax": buyer_adv,
        "registration_fee": reg_fee,
        "total_seller_tax": _money(cvt + seller_adv),
        "total_buyer_tax": _money(stamp + buyer_adv + reg_fee),
        "undervalued": declared_value < fbr_value,
    }


def generate_psid():
    # Mock PSID. Real PSIDs come from the FBR/1Link integration.
    while True:
        psid = "PSID" + "".join(str(random.randint(0, 9)) for _ in range(13))
        if not models.TaxAssessment.objects.filter(psid=psid).exists():
            return psid


def guess_area_name(address):
    """Fallback: find a known valuation area name inside the land address."""
    address = (address or "").lower()
    names = (
        models.ValuationRate.objects
        .filter(is_active=True)
        .values_list("area_name", flat=True)
        .distinct()
    )
    for name in sorted(names, key=len, reverse=True):
        if name.lower() in address:
            return name
    return ""


def assess_request(land_request):
    """Create (or return) the TaxAssessment for a purchase request.

    Land.area is in square feet and converted to marla. If no valuation rate matches, FBR value
    is 0 and tax is charged on the declared amount only.
    """
    existing = models.TaxAssessment.objects.filter(request=land_request).first()
    if existing:
        return existing

    config = get_active_tax_config()
    if config is None:
        return None

    land = land_request.land
    area_name = land.area_name or guess_area_name(land.address)
    fbr_value = Decimal("0.00")
    if area_name:
        marla = Decimal(land.area) / SQFT_PER_MARLA
        fbr_value, _ = lookup_fbr_value(area_name, marla, land.property_type)

    result = calculate_property_tax(land_request.amount, fbr_value, config)
    return models.TaxAssessment.objects.create(
        request=land_request,
        land=land,
        psid=generate_psid(),
        **result,
    )


def unpaid_psid(land_request):
    """Return the PSID if the request's tax is unpaid, else None."""
    a = assess_request(land_request)
    if a is None or a.paid:
        return None
    return a.psid



def validate_transfer_tax(land_request):
    """
    Fail-closed tax gate for transfer preparation.

    This function never creates or recalculates an assessment.
    FBR clearance is the application's recorded officer decision,
    not a live FBR verification.
    """
    if get_active_tax_config() is None:
        return {
            "ok": False,
            "status": 503,
            "error": "Tax configuration is unavailable. Transfer requires manual review.",
        }

    assessment = models.TaxAssessment.objects.filter(
        request_id=land_request.pk,
        land_id=land_request.land_id,
    ).first()

    if assessment is None:
        return {
            "ok": False,
            "status": 409,
            "error": "Tax assessment is missing. Transfer requires tax assessment review.",
        }

    if not assessment.paid:
        return {
            "ok": False,
            "status": 402,
            "error": (
                "Tax PSID " + assessment.psid +
                " is unpaid. Pay it under Tax & Fees before the transfer."
            ),
            "psid": assessment.psid,
        }

    clearance = (
        models.FbrClearance.objects
        .select_related("reviewed_by")
        .filter(land_id=land_request.land_id)
        .first()
    )

    if clearance is None:
        return {
            "ok": False,
            "status": 403,
            "error": "FBR clearance is missing. Obtain clearance from an authorized FBR Officer.",
        }

    if clearance.status != "clear":
        return {
            "ok": False,
            "status": 403,
            "error": "FBR clearance is not clear. Resolve the outstanding dues before transfer.",
        }

    reviewer = clearance.reviewed_by

    if (
        reviewer is None
        or not reviewer.is_active
        or clearance.reviewed_at is None
        or not (
            reviewer.is_superuser
            or reviewer.groups.filter(name="FBR Officer").exists()
        )
        or not clearance.dues_amount.is_finite()
        or clearance.dues_amount != 0
    ):
        return {
            "ok": False,
            "status": 403,
            "error": (
                "FBR clearance review is incomplete or invalid. "
                "An active authorized FBR Officer must review the clearance."
            ),
        }

    return {"ok": True}
