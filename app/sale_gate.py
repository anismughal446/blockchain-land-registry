from app import models


def sale_blockers(land):
    """Return reasons why this land cannot be listed for sale."""
    from app.views import _active_transfer_restriction_for_land
    from app.mortgage import active_mortgage

    out = []
    if not land.verfy:
        out.append("land is not government verified")
    if active_mortgage(land):
        out.append("active bank mortgage")
    if _active_transfer_restriction_for_land(land):
        out.append("active court restriction")
    if models.TaxAssessment.objects.filter(land=land, paid=False).exists():
        out.append("unpaid tax PSID")
    c = models.FbrClearance.objects.filter(land=land).first()
    if c is None:
        out.append("FBR clearance pending")
    elif c.status != "clear":
        out.append("FBR dues pending")
    return out
