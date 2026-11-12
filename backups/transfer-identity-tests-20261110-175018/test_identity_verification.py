from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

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


class IdentityVerificationEnforcementTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(
            username="identity_enforce_seller",
            password="TestPass123!",
            wallet="identity-enforce-seller-wallet",
        )
        self.buyer = User.objects.create_user(
            username="identity_enforce_buyer",
            password="TestPass123!",
            wallet="identity-enforce-buyer-wallet",
        )
        self.land = Land.objects.create(
            user=self.seller,
            area=5,
            address="Identity enforcement test property",
            price=100000,
            survey_no="IDENTITY-ENFORCE-001",
            document=SimpleUploadedFile(
                "identity-enforce.txt",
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

    def create_verification(self, user, role, **kwargs):
        defaults = {
            "consent_recorded_at": timezone.now(),
            "cnic_status": "verified",
            "biometric_status": "verified",
            "fee_status": "paid",
            "fee_payment_reference": "TEST-PAYMENT-REFERENCE",
            "identity_provider_reference": "TEST-PROVIDER-REFERENCE",
            "verified_at": timezone.now(),
            "expires_at": timezone.now() + timedelta(days=1),
        }
        defaults.update(kwargs)
        return IdentityVerification.objects.create(
            transfer_request=self.transfer_request,
            user=user,
            role=role,
            **defaults
        )

    @override_settings(NADRA_ENFORCE=True)
    def test_missing_buyer_verification_blocks_buyer(self):
        from app.nadra_mock import identity_missing
        self.create_verification(self.seller, "seller")
        self.assertEqual(identity_missing(self.transfer_request), "buyer")

    @override_settings(NADRA_ENFORCE=True)
    def test_missing_seller_verification_blocks_seller(self):
        from app.nadra_mock import identity_missing
        self.create_verification(self.buyer, "buyer")
        self.assertEqual(identity_missing(self.transfer_request), "seller")

    @override_settings(NADRA_ENFORCE=True)
    def test_valid_both_participants_pass(self):
        from app.nadra_mock import identity_missing
        self.create_verification(self.buyer, "buyer")
        self.create_verification(self.seller, "seller")
        self.assertIsNone(identity_missing(self.transfer_request))

    @override_settings(NADRA_ENFORCE=True)
    def test_unpaid_fee_blocks_participant(self):
        from app.nadra_mock import identity_missing
        self.create_verification(
            self.buyer, "buyer", fee_status="unpaid"
        )
        self.create_verification(self.seller, "seller")
        self.assertEqual(identity_missing(self.transfer_request), "buyer")

    @override_settings(NADRA_ENFORCE=True)
    def test_missing_provider_reference_blocks_mock_status(self):
        from app.nadra_mock import identity_missing
        self.create_verification(
            self.buyer, "buyer", identity_provider_reference=""
        )
        self.create_verification(self.seller, "seller")
        self.assertEqual(identity_missing(self.transfer_request), "buyer")

    @override_settings(NADRA_ENFORCE=True)
    def test_expired_verification_blocks_participant(self):
        from app.nadra_mock import identity_missing
        self.create_verification(
            self.buyer, "buyer",
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.create_verification(self.seller, "seller")
        self.assertEqual(identity_missing(self.transfer_request), "buyer")

    @override_settings(NADRA_ENFORCE=True)
    def test_wrong_user_record_does_not_verify_buyer(self):
        from app.nadra_mock import identity_missing
        unrelated = User.objects.create_user(
            username="identity_unrelated_user",
            password="TestPass123!",
        )
        self.create_verification(unrelated, "buyer")
        self.create_verification(self.seller, "seller")
        self.assertEqual(identity_missing(self.transfer_request), "buyer")

    @override_settings(NADRA_ENFORCE=False)
    def test_enforcement_disabled_does_not_block(self):
        from app.nadra_mock import identity_missing
        self.assertIsNone(identity_missing(self.transfer_request))
