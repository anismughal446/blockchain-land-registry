from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from app import models

B = "django.contrib.auth.backends.ModelBackend"
URL = "/government/fraud-alerts/"


class FraudAlertTests(TestCase):
    def setUp(self):
        self.owner = self._u("f_owner", "1", "1111111111111")
        self.buyer = self._u("f_buyer", "2", "2222222222222")
        self.fbr = self._u("f_fbr", "3", "3333333333333", "FBR Officer")
        self.citizen = self._u("f_cit", "4", "4444444444444")

    def _u(self, name, n, cnic, group=None):
        u = models.User.objects.create_user(
            username=name, password="x", wallet="fw" + n, cnic=cnic)
        if group:
            u.groups.add(Group.objects.get_or_create(name=group)[0])
        return u

    def _land(self, i):
        return models.Land.objects.create(
            user=self.owner, area=1, address="P%d" % i, price=1,
            survey_no="F-%d" % i, verfy=True,
            document=SimpleUploadedFile("d.txt", b"x"))

    def test_citizen_forbidden_fbr_allowed(self):
        self.client.force_login(self.citizen, backend=B)
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.client.force_login(self.fbr, backend=B)
        self.assertEqual(self.client.get(URL).status_code, 200)

    def test_multiple_properties_under_one_cnic_are_not_flagged(self):
        for i in range(5):
            self._land(i)
        self.client.force_login(self.fbr, backend=B)
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(b"1111111111111", r.content)
        self.assertNotIn(b"One CNIC", r.content)

    def test_open_offer_on_mortgaged_land_flagged(self):
        land = self._land(9)
        models.Request.objects.create(sender=self.buyer, land=land, amount=1)
        models.Mortgage.objects.create(
            land=land, bank_name="B", loan_amount=1, created_by=self.fbr)
        self.client.force_login(self.fbr, backend=B)
        r = self.client.get(URL)
        self.assertIn(b"P9", r.content)
        self.assertIn(b"mortgaged land", r.content)
