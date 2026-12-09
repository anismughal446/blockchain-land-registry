from django.test import TestCase
from django.urls import reverse

from app import models


class SystemMonitoringDashboardTests(TestCase):
    def setUp(self):
        self.url = reverse("system-monitoring")

        self.admin = models.User.objects.create_user(
            username="monitoring_test_admin",
            password="test-password",
            cnic="5555555555555",
            wallet="0x" + "5" * 40,
        )
        self.admin.is_staff = True
        self.admin.is_superuser = True
        self.admin.save(update_fields=["is_staff", "is_superuser"])

        self.normal_user = models.User.objects.create_user(
            username="monitoring_test_user",
            password="test-password",
            cnic="6666666666666",
            wallet="0x" + "6" * 40,
        )

    def test_superuser_can_view_central_alert_dashboard(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Central Alerts & Review")
        self.assertEqual(response.context["central_alert_total"], 0)
        self.assertEqual(response.context["central_alert_open"], 0)

    def test_normal_user_is_forbidden(self):
        self.client.force_login(self.normal_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)
