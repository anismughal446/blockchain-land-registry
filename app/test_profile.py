from django.test import TestCase
from django.urls import reverse

from app import models
from app.forms import UserProfileForm


class CitizenProfileManagementTests(TestCase):
    def setUp(self):
        self.user = models.User.objects.create_user(
            username="profile_citizen",
            password="test-password-123",
            first_name="Original",
            last_name="Citizen",
            email="profile@example.com",
            phone="03001234567",
            address="Old address",
            account_type="buyer",
            cnic="5555555555555",
            wallet="0x" + "5" * 40,
            private="do-not-change-this-secret",
        )
        self.url = reverse("user-profile")
        self.client.force_login(self.user)

    def test_profile_page_loads_for_authenticated_user(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My Profile")
        self.assertContains(response, "Original")
        self.assertContains(response, "profile@example.com")

    def test_profile_form_excludes_protected_fields(self):
        form = UserProfileForm(instance=self.user)

        self.assertEqual(
            set(form.fields),
            {
                "first_name",
                "last_name",
                "email",
                "phone",
                "address",
                "account_type",
            },
        )
        for protected in ("username", "cnic", "wallet", "private"):
            self.assertNotIn(protected, form.fields)

    def test_profile_update_changes_only_allowed_fields(self):
        response = self.client.post(
            self.url,
            {
                "first_name": "Updated",
                "last_name": "Citizen",
                "email": "  UPDATED@Example.COM ",
                "phone": "+923001234567",
                "address": "New address",
                "account_type": "both",
                "username": "attacker_username",
                "cnic": "1111111111111",
                "wallet": "0x" + "1" * 40,
                "private": "attacker-private-key",
            },
        )

        self.assertRedirects(response, self.url)

        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Updated")
        self.assertEqual(self.user.email, "updated@example.com")
        self.assertEqual(self.user.phone, "+923001234567")
        self.assertEqual(self.user.address, "New address")
        self.assertEqual(self.user.account_type, "both")

        self.assertEqual(self.user.username, "profile_citizen")
        self.assertEqual(self.user.cnic, "5555555555555")
        self.assertEqual(self.user.wallet, "0x" + "5" * 40)
        self.assertEqual(
            self.user.private,
            "do-not-change-this-secret",
        )

    def test_duplicate_email_is_rejected(self):
        models.User.objects.create_user(
            username="another_profile_user",
            password="test-password-123",
            email="taken@example.com",
            cnic="6666666666666",
            wallet="0x" + "6" * 40,
        )

        response = self.client.post(
            self.url,
            {
                "first_name": "Original",
                "last_name": "Citizen",
                "email": "TAKEN@example.com",
                "phone": "03001234567",
                "address": "Old address",
                "account_type": "buyer",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "email",
            "An account with this email address already exists.",
        )

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "profile@example.com")

    def test_invalid_phone_is_rejected(self):
        response = self.client.post(
            self.url,
            {
                "first_name": "Original",
                "last_name": "Citizen",
                "email": "profile@example.com",
                "phone": "12345",
                "address": "Old address",
                "account_type": "buyer",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("phone", response.context["form"].errors)

    def test_blank_phone_is_allowed_for_existing_accounts(self):
        response = self.client.post(
            self.url,
            {
                "first_name": "Original",
                "last_name": "Citizen",
                "email": "profile@example.com",
                "phone": "",
                "address": "Old address",
                "account_type": "buyer",
            },
        )

        self.assertRedirects(response, self.url)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, "")

    def test_profile_requires_login(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)
