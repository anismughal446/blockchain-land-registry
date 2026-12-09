from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader


def generate_fard_pdf(fard):
    """
    Generate the official Fard PDF in memory.

    The returned BytesIO contains the exact PDF bytes that will
    subsequently be stored in Django and hashed for blockchain
    verification.
    """

    buffer = BytesIO()

    pdf = canvas.Canvas(
        buffer,
        pagesize=A4
    )

    width, height = A4

    # ---------------------------------------------------------
    # PAGE BORDER
    # ---------------------------------------------------------

    pdf.setLineWidth(1)
    pdf.rect(
        15 * mm,
        15 * mm,
        width - 30 * mm,
        height - 30 * mm
    )

    # ---------------------------------------------------------
    # HEADER
    # ---------------------------------------------------------

    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawCentredString(
        width / 2,
        height - 32 * mm,
        "GOVERNMENT LAND RECORD"
    )

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawCentredString(
        width / 2,
        height - 42 * mm,
        "OWNERSHIP FARD"
    )

    pdf.setFont("Helvetica", 9)
    pdf.drawCentredString(
        width / 2,
        height - 49 * mm,
        "Digitally Issued Land Ownership Record"
    )

    # ---------------------------------------------------------
    # FARD INFORMATION
    # ---------------------------------------------------------

    y = height - 68 * mm

    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        25 * mm,
        y,
        "Fard Information"
    )

    y -= 8 * mm

    pdf.setFont("Helvetica", 10)

    rows = [
        ("Fard Number", fard.fard_no),
        ("Request Number", fard.request.request_no),
        (
            "Issue Date",
            fard.issue_date.strftime("%Y-%m-%d %H:%M:%S")
            if fard.issue_date
            else ""
        ),
        (
            "Valid Until",
            fard.valid_until.strftime("%Y-%m-%d %H:%M:%S")
            if fard.valid_until
            else "Not specified"
        ),
    ]

    for label, value in rows:
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(28 * mm, y, f"{label}:")
        pdf.setFont("Helvetica", 9)
        pdf.drawString(72 * mm, y, str(value))
        y -= 7 * mm

    # ---------------------------------------------------------
    # OWNER INFORMATION
    # ---------------------------------------------------------

    y -= 5 * mm

    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        25 * mm,
        y,
        "Owner Information"
    )

    y -= 8 * mm

    owner_rows = [
        (
            "Username",
            getattr(fard.owner, "username", "")
        ),
        (
            "Full Name",
            getattr(fard.owner, "get_full_name", lambda: "")()
            or getattr(fard.owner, "username", "")
        ),
    ]

    for label, value in owner_rows:
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(28 * mm, y, f"{label}:")
        pdf.setFont("Helvetica", 9)
        pdf.drawString(72 * mm, y, str(value))
        y -= 7 * mm

    # ---------------------------------------------------------
    # LAND INFORMATION
    # ---------------------------------------------------------

    y -= 5 * mm

    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        25 * mm,
        y,
        "Land Information"
    )

    y -= 8 * mm

    land_rows = [
        ("Land ID", getattr(fard.land, "id", "")),
        ("Survey Number", getattr(fard.land, "survey_no", "")),
        ("Address", getattr(fard.land, "address", "")),
        ("Area", getattr(fard.land, "area", "")),
        ("Price", getattr(fard.land, "price", "")),
    ]

    for label, value in land_rows:
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(28 * mm, y, f"{label}:")
        pdf.setFont("Helvetica", 9)

        # Keep long addresses inside the page.
        text = str(value)

        if len(text) > 75:
            text = text[:72] + "..."

        pdf.drawString(
            72 * mm,
            y,
            text
        )

        y -= 7 * mm

    # ---------------------------------------------------------
    # REQUEST / GOVERNMENT REMARKS
    # ---------------------------------------------------------

    y -= 5 * mm

    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        25 * mm,
        y,
        "Official Remarks"
    )

    y -= 8 * mm

    remarks = fard.remarks or "No remarks."

    pdf.setFont("Helvetica", 9)

    # Basic wrapping.
    words = remarks.split()
    line = ""

    for word in words:
        test_line = f"{line} {word}".strip()

        if pdf.stringWidth(test_line, "Helvetica", 9) > 155 * mm:
            pdf.drawString(
                28 * mm,
                y,
                line
            )
            y -= 5 * mm
            line = word
        else:
            line = test_line

    if line:
        pdf.drawString(
            28 * mm,
            y,
            line
        )

    # ---------------------------------------------------------
    # BLOCKCHAIN NOTICE
    # ---------------------------------------------------------

    y -= 15 * mm

    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        25 * mm,
        y,
        "Blockchain Verification"
    )

    y -= 8 * mm

    pdf.setFont("Helvetica", 8)

    pdf.drawString(
        28 * mm,
        y,
        "This document is linked to a blockchain record."
    )

    y -= 5 * mm

    pdf.drawString(
        28 * mm,
        y,
        "The stored PDF document hash is used for integrity verification."
    )

    # ---------------------------------------------------------
    # FOOTER
    # ---------------------------------------------------------

    pdf.setFont("Helvetica", 7)

    pdf.drawCentredString(
        width / 2,
        22 * mm,
        "This is a digitally generated land ownership record."
    )

    pdf.drawCentredString(
        width / 2,
        18 * mm,
        "Verify authenticity using the Fard verification portal."
    )

    # ---------------------------------------------------------
    # QR CODE (verification link; the hash cannot be inside the PDF
    # because it is computed from the finished PDF)
    # ---------------------------------------------------------

    from urllib.parse import quote
    from django.conf import settings
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode import qr
    from reportlab.graphics.shapes import Drawing

    base = getattr(settings, "SITE_BASE_URL", "http://127.0.0.1:8000")
    verify_url = "%s/fard/verify/?fard_no=%s" % (
        base.rstrip("/"), quote(fard.fard_no)
    )
    widget = qr.QrCodeWidget(verify_url)
    x1, y1, x2, y2 = widget.getBounds()
    size = 28 * mm
    drawing = Drawing(
        size, size,
        transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0],
    )
    drawing.add(widget)
    renderPDF.draw(drawing, pdf, width - 45 * mm, 28 * mm)
    pdf.setFont("Helvetica", 6)
    pdf.drawCentredString(width - 31 * mm, 25 * mm, "Scan to verify")

    pdf.showPage()
    pdf.save()

    buffer.seek(0)

    return buffer
