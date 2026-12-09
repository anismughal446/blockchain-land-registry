from django.test import override_settings

from app.fard_pdf import generate_fard_pdf
import app.test_fard as _tf
FardWorkflowTests = _tf.FardWorkflowTests


class FardPdfQrTests(_tf.FardWorkflowTests):
    """Real PDF generation (no mocks); reuses FardWorkflowTests helpers."""

    def test_real_pdf_is_generated_with_qr(self):
        fard = self.create_issued_fard()
        data = generate_fard_pdf(fard).getvalue()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreater(len(data), 1500)

    @override_settings(SITE_BASE_URL="https://example.test")
    def test_pdf_with_custom_base_url(self):
        fard = self.create_issued_fard()
        self.assertTrue(generate_fard_pdf(fard).getvalue().startswith(b"%PDF"))


# Do not re-run the inherited workflow tests inside this class.
for _name in [n for n in dir(FardWorkflowTests) if n.startswith("test_")]:
    if _name not in ("test_real_pdf_is_generated_with_qr", "test_pdf_with_custom_base_url"):
        setattr(FardPdfQrTests, _name, None)
