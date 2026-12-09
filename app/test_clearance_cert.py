from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from app import models
from app.cert_views import _token

B = "django.contrib.auth.backends.ModelBackend"


class ClearanceCertTests(TestCase):
    def setUp(self):
        self.owner = models.User.objects.create_user(
            username="cert_owner", password="x", wallet="cw1", cnic="1" * 13)
        self.other = models.User.objects.create_user(
            username="cert_other", password="x", wallet="cw2", cnic="2" * 13)
        self.land = models.Land.objects.create(
            user=self.owner, area=1, address="Cert plot", price=1,
            survey_no="C-1", verfy=True,
            document=SimpleUploadedFile("d.txt", b"x"))

    def _clear(self):
        return models.FbrClearance.objects.create(
            land=self.land, status="clear", dues_amount=0,
            reviewed_by=self.owner, reviewed_at=timezone.now())

    def test_pdf_requires_clearance(self):
        self.client.force_login(self.owner, backend=B)
        r = self.client.get("/user/clearance-certificate/%d/pdf/" % self.land.id)
        self.assertEqual(r.status_code, 404)

    def test_pdf_and_verify_when_clear(self):
        c = self._clear()
        self.client.force_login(self.owner, backend=B)
        r = self.client.get("/user/clearance-certificate/%d/pdf/" % self.land.id)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))
        v = self.client.get("/fbr/certificate/verify/", {"t": _token(c)})
        self.assertIn(b"VALID", v.content)
        self.assertNotIn(b"NOT VALID", v.content)

    def test_tampered_token_and_other_user(self):
        c = self._clear()
        v = self.client.get("/fbr/certificate/verify/", {"t": _token(c) + "x"})
        self.assertIn(b"NOT VALID", v.content)
        self.client.force_login(self.other, backend=B)
        r = self.client.get("/user/clearance-certificate/%d/pdf/" % self.land.id)
        self.assertEqual(r.status_code, 403)
