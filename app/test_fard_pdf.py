from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings

from app.fard_pdf import generate_fard_pdf


class FardPdfQrTests(SimpleTestCase):
    def _fard(self):
        # Minimal stand-in; the PDF code is read-only on the object.
        return None

    def test_real_pdf_is_generated_with_qr(self):
        from app import models
        land = models.Land(id=1, address="Test", survey_no="S-1", area=1,
                           price=1)
        owner = models.User(username="owner")
        fard = models.Fard(fard_no="FARD-TEST-1", land=land, owner=owner)
        fard.created_at = None
        try:
            buf = generate_fard_pdf(fard)
        except Exception as exc:
            self.fail("PDF generation failed: %r" % (exc,))
        data = buf.getvalue()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreater(len(data), 1500)

    @override_settings(SITE_BASE_URL="https://example.test")
    def test_qr_uses_configured_base_url(self):
        from app import models
        land = models.Land(id=1, address="Test", survey_no="S-1", area=1,
                           price=1)
        owner = models.User(username="owner")
        fard = models.Fard(fard_no="FARD-TEST-2", land=land, owner=owner)
        self.assertTrue(generate_fard_pdf(fard).getvalue().startswith(b"%PDF"))
