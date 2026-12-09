from io import BytesIO

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.html import escape

from app import models

SALT = "fbr-clearance-cert"


def _clear(land):
    c = (models.FbrClearance.objects.filter(land=land)
         .select_related("reviewed_by").first())
    if c and c.status == "clear" and c.reviewed_at and c.dues_amount == 0:
        return c
    return None


def _token(c):
    return signing.dumps(
        {"l": c.land_id, "c": c.pk, "t": c.reviewed_at.isoformat()},
        salt=SALT)


def _verify_url(c):
    base = getattr(settings, "SITE_BASE_URL", "http://127.0.0.1:8000")
    return "%s/fbr/certificate/verify/?t=%s" % (base.rstrip("/"), _token(c))


@login_required
def my_certificates(request):
    lands = models.Land.objects.filter(user=request.user, verfy=True)
    rows = [{"land": l, "ok": _clear(l) is not None} for l in lands]
    return render(request, "user/clearance-certificates.html", {"rows": rows})


@login_required
def certificate_pdf(request, land_id):
    land = get_object_or_404(models.Land, pk=land_id)
    if land.user_id != request.user.id and not request.user.is_superuser:
        return HttpResponse("403 Forbidden", status=403)
    c = _clear(land)
    if c is None:
        return HttpResponse("No valid FBR clearance for this property.",
                            status=404)
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode import qr
    from reportlab.graphics.shapes import Drawing
    buf = BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    pdf.setFillColor(HexColor("#13815c"))
    pdf.rect(0, h - 45 * mm, w, 45 * mm, fill=1, stroke=0)
    pdf.setFillColor(white)
    pdf.setFont("Helvetica-Bold", 20)
    pdf.drawCentredString(w / 2, h - 22 * mm, "FBR PROPERTY CLEARANCE")
    pdf.setFont("Helvetica", 11)
    pdf.drawCentredString(w / 2, h - 32 * mm, "GREEN CERTIFICATE - NO DUES PENDING")
    pdf.setFillColor(HexColor("#172033"))
    pdf.setFont("Helvetica", 11)
    rev = c.reviewed_by.username if c.reviewed_by_id else "-"
    lines = [
        ("Certificate No", "FBR-CLR-%s-%s" % (land.id, c.pk)),
        ("Property", land.address), ("Survey No", land.survey_no or "-"),
        ("Owner", land.user.username), ("Status", "CLEAR"),
        ("Reviewed by", rev),
        ("Reviewed at", c.reviewed_at.strftime("%Y-%m-%d %H:%M")),
    ]
    y = h - 65 * mm
    for k, v in lines:
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(25 * mm, y, k + ":")
        pdf.setFont("Helvetica", 11)
        pdf.drawString(65 * mm, y, str(v)[:70])
        y -= 9 * mm
    wd = qr.QrCodeWidget(_verify_url(c))
    x1, y1, x2, y2 = wd.getBounds()
    s = 32 * mm
    d = Drawing(s, s, transform=[s / (x2 - x1), 0, 0, s / (y2 - y1), 0, 0])
    d.add(wd)
    renderPDF.draw(d, pdf, 25 * mm, 30 * mm)
    pdf.setFont("Helvetica", 8)
    pdf.drawString(62 * mm, 45 * mm, "Scan to verify. Valid only while the")
    pdf.drawString(62 * mm, 40 * mm, "clearance is current; ends on ownership transfer.")
    pdf.showPage()
    pdf.save()
    r = HttpResponse(buf.getvalue(), content_type="application/pdf")
    r["Content-Disposition"] = 'inline; filename="fbr-clearance-%s.pdf"' % land.id
    return r


def certificate_verify(request):
    ok, land = False, None
    try:
        d = signing.loads(request.GET.get("t", ""), salt=SALT)
        c = (models.FbrClearance.objects.select_related("land")
             .filter(pk=d["c"], land_id=d["l"]).first())
        if c and _clear(c.land) and c.reviewed_at.isoformat() == d["t"]:
            ok, land = True, c.land
    except signing.BadSignature:
        pass
    if ok:
        body = ("<h2 style='color:#13815c'>VALID: FBR clearance is current</h2>"
                "<p>Property: %s</p>" % escape(land.address))
    else:
        body = "<h2 style='color:#c0392b'>NOT VALID</h2><p>Invalid, tampered or expired.</p>"
    return HttpResponse("<!doctype html><meta charset=utf-8><body style='font-family:Arial;margin:40px'>%s</body>" % body)
