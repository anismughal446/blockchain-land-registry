from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from app import models

B = "django.contrib.auth.backends.ModelBackend"
URL = "/government/person-properties/"


class PersonPropertiesTests(TestCase):
    def setUp(self):
        self.owner = self._u("p_owner", "1", "1234567890123")
        self.officer = self._u("p_off", "2", "2222222222222", "Fard Officer")
        self.citizen = self._u("p_cit", "3", "3333333333333")
        for i in range(2):
            models.Land.objects.create(
                user=self.owner, area=1, address="Plot %d" % i, price=1,
                survey_no="PP-%d" % i, verfy=True,
                document=SimpleUploadedFile("d.txt", b"x"))

    def _u(self, name, n, cnic, group=None):
        u = models.User.objects.create_user(
            username=name, password="x", wallet="pw" + n, cnic=cnic)
        if group:
            u.groups.add(Group.objects.get_or_create(name=group)[0])
        return u

    def test_officer_finds_properties(self):
        self.client.force_login(self.officer, backend=B)
        r = self.client.get(URL, {"cnic": "12345-6789012-3"})
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Plot 0", r.content)
        self.assertIn(b"Plot 1", r.content)

    def test_citizen_forbidden(self):
        self.client.force_login(self.citizen, backend=B)
        self.assertEqual(self.client.get(URL, {"cnic": "1234567890123"}).status_code, 403)

    def test_bad_cnic_rejected(self):
        self.client.force_login(self.officer, backend=B)
        r = self.client.get(URL, {"cnic": "123"})
        self.assertIn(b"exactly 13 digits", r.content)
