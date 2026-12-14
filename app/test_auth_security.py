from django.test import TestCase, override_settings
from django.urls import reverse

from axes.handlers.proxy import AxesProxyHandler
from app.models import User


@override_settings(
    AXES_ENABLED=True,
    AXES_FAILURE_LIMIT=5,
    AXES_COOLOFF_TIME=0.25,
    AXES_LOCKOUT_PARAMETERS=["username", "ip_address"],
    AXES_RESET_ON_SUCCESS=True,
)
class AxesLoginSecurityTests(TestCase):

    def setUp(self):
        self.username = "axes_security_user"
        self.password = "SecureTestPass!938"

        self.user = User.objects.create_user(
            username=self.username,
            password=self.password,
            wallet="axes-security-test-wallet",
            is_active=True,
        )

        self.login_url = reverse("login")

    def test_five_failed_attempts_block_correct_password(self):
        for attempt in range(5):
            self.client.post(
                self.login_url,
                {
                    "username": self.username,
                    "password": "WrongPassword!123",
                },
            )

        response = self.client.post(
            self.login_url,
            {
                "username": self.username,
                "password": self.password,
            },
        )

        self.assertNotIn("_auth_user_id", self.client.session)

        self.assertTrue(
            AxesProxyHandler.is_locked(
                response.wsgi_request,
                credentials={"username": self.username},
            )
        )

    def test_successful_login_resets_previous_failures(self):
        for attempt in range(2):
            self.client.post(
                self.login_url,
                {
                    "username": self.username,
                    "password": "WrongPassword!123",
                },
            )

        response = self.client.post(
            self.login_url,
            {
                "username": self.username,
                "password": self.password,
            },
        )

        self.assertIn("_auth_user_id", self.client.session)

        failures = AxesProxyHandler.get_failures(
            response.wsgi_request,
            credentials={"username": self.username},
        )

        self.assertEqual(failures, 0)
