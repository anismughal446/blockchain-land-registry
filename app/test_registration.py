from django.db import IntegrityError, transaction
from django.test import TestCase

from app.forms import SignUpForm
from app.models import User


class CitizenRegistrationCNICTests(TestCase):

    def setUp(self):
        self.existing_user = User.objects.create_user(
            username="existing_citizen",
            password="TestPass123!",
            email="existing@example.com",
            phone="03001234567",
            cnic="3520212345671",
            wallet="existing-registration-wallet",
        )

    def valid_form_data(self, **overrides):
        data = {
            "first_name": "Test",
            "last_name": "Citizen",
            "username": "new_citizen",
            "email": "new@example.com",
            "phone": "03001234567",
            "account_type": "both",
            "cnic": "3520212345672",
            "wallet": "new-registration-wallet",
            "password1": "StrongPass!2026",
            "password2": "StrongPass!2026",
        }
        data.update(overrides)
        return data

    def test_duplicate_cnic_is_rejected_by_registration_form(self):
        form = SignUpForm(data=self.valid_form_data(
            cnic=self.existing_user.cnic
        ))

        self.assertFalse(form.is_valid())
        self.assertIn("cnic", form.errors)

    def test_new_unique_cnic_registration_is_valid(self):
        form = SignUpForm(data=self.valid_form_data())

        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()

        self.assertEqual(user.cnic, "3520212345672")

    def test_invalid_cnic_format_is_rejected(self):
        form = SignUpForm(data=self.valid_form_data(cnic="12345"))

        self.assertFalse(form.is_valid())
        self.assertIn("cnic", form.errors)

    def test_database_rejects_duplicate_nonempty_cnic(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username="duplicate_citizen",
                    password="TestPass123!",
                    cnic=self.existing_user.cnic,
                    wallet="duplicate-registration-wallet",
                )

    def test_multiple_blank_legacy_cnic_accounts_are_allowed(self):
        first = User.objects.create_user(
            username="legacy_blank_one",
            password="TestPass123!",
            wallet="legacy-blank-wallet-one",
            cnic="",
        )
        second = User.objects.create_user(
            username="legacy_blank_two",
            password="TestPass123!",
            wallet="legacy-blank-wallet-two",
            cnic="",
        )

        self.assertEqual(first.cnic, "")
        self.assertEqual(second.cnic, "")

    def test_password_shorter_than_eight_characters_is_rejected(self):
        form = SignUpForm(data=self.valid_form_data(
            password1="Ab1!",
            password2="Ab1!",
        ))

        self.assertFalse(form.is_valid())
        error_codes = {
            error.code
            for error in form.errors.as_data().get("password2", [])
        }
        self.assertIn("password_too_short", error_codes)

    def test_common_password_is_rejected(self):
        form = SignUpForm(data=self.valid_form_data(
            password1="password",
            password2="password",
        ))

        self.assertFalse(form.is_valid())
        error_codes = {
            error.code
            for error in form.errors.as_data().get("password2", [])
        }
        self.assertIn("password_too_common", error_codes)

    def test_entirely_numeric_password_is_rejected(self):
        form = SignUpForm(data=self.valid_form_data(
            password1="12345678",
            password2="12345678",
        ))

        self.assertFalse(form.is_valid())
        error_codes = {
            error.code
            for error in form.errors.as_data().get("password2", [])
        }
        self.assertIn("password_entirely_numeric", error_codes)
