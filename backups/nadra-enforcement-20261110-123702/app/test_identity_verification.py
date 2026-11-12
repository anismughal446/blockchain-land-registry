from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from app.models import IdentityVerification, Land, Request


User = get_user_model()


class IdentityVerificationConsentTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(
            username="identity_test_seller",
            password="TestPass123!",
            wallet="identity-test-seller-wallet",
        )
        self.buyer = User.objects.create_user(
            username="identity_test_buyer",
            password="TestPass123!",
            wallet="identity-test-buyer-wallet",
        )

        self.land = Land.objects.create(
            user=self.seller,
            area=5,
            address="Temporary test property",
            price=100000,
            survey_no="IDENTITY-TEST-PARCEL-001",
            document=SimpleUploadedFile(
                "identity-test-document.txt",
                b"Test-only document",
                content_type="text/plain",
            ),
        )

        self.transfer_request = Request.objects.create(
            sender=self.buyer,
            land=self.land,
            amount=100000,
            status=True,
            offer_accept=True,
        )

        self.url = reverse("identity-verification")
        self.client.force_login(self.buyer, backend="django.contrib.auth.backends.ModelBackend")

    def test_valid_consent_creates_pending_verification(self):
        response = self.client.post(
            self.url,
            {
                "request_id": str(self.transfer_request.pk),
                "role": "buyer",
                "consent": "on",
            },
        )

        self.assertEqual(response.status_code, 302)

        verification = IdentityVerification.objects.get(
            transfer_request=self.transfer_request,
            user=self.buyer,
            role="buyer",
        )

        self.assertIsNotNone(verification.consent_recorded_at)
        self.assertEqual(verification.fee_amount,
                         settings.IDENTITY_VERIFICATION_FEE)
        self.assertEqual(verification.cnic_status, "pending")
        self.assertEqual(verification.biometric_status, "pending")
        self.assertEqual(verification.fee_status, "unpaid")
        self.assertIsNone(verification.verified_at)
        self.assertEqual(verification.identity_provider_reference, "")
        self.assertEqual(verification.fee_payment_reference, "")

    def test_missing_consent_does_not_create_record(self):
        response = self.client.post(
            self.url,
            {
                "request_id": str(self.transfer_request.pk),
                "role": "buyer",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            IdentityVerification.objects.filter(
                transfer_request=self.transfer_request,
                user=self.buyer,
            ).exists()
        )

    def test_invalid_role_does_not_create_record(self):
        response = self.client.post(
            self.url,
            {
                "request_id": str(self.transfer_request.pk),
                "role": "administrator",
                "consent": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            IdentityVerification.objects.filter(
                transfer_request=self.transfer_request,
                user=self.buyer,
            ).exists()
        )
