from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from app import models

B = "django.contrib.auth.backends.ModelBackend"
URL = "/user/offer-status/"


class OfferStatusTests(TestCase):
    def setUp(self):
        self.seller = self._u("s_seller", "1", "1" * 13)
        self.buyer = self._u("s_buyer", "2", "2" * 13)
        self.other = self._u("s_other", "3", "3" * 13)
        self.land = models.Land.objects.create(
            user=self.seller, area=1, address="Track plot", price=1,
            survey_no="T-1", verfy=True,
            document=SimpleUploadedFile("d.txt", b"x"))
        self.offer = models.Request.objects.create(
            sender=self.buyer, land=self.land, amount=500)

    def _u(self, name, n, cnic):
        return models.User.objects.create_user(
            username=name, password="x", wallet="sw" + n, cnic=cnic)

    def test_buyer_and_seller_see_offer(self):
        for u in (self.buyer, self.seller):
            self.client.force_login(u, backend=B)
            r = self.client.get(URL)
            self.assertEqual(r.status_code, 200)
            self.assertIn(b"Track plot", r.content)
            self.assertIn(b"Offer sent", r.content)

    def test_unrelated_user_sees_nothing(self):
        self.client.force_login(self.other, backend=B)
        r = self.client.get(URL)
        self.assertNotIn(b"Track plot", r.content)

    def test_rejected_offer_shows_blocked(self):
        self.offer.offer_reject = True
        self.offer.save()
        self.client.force_login(self.buyer, backend=B)
        self.assertIn(b"Offer rejected", self.client.get(URL).content)

    def test_login_required(self):
        self.assertEqual(self.client.get(URL).status_code, 302)
