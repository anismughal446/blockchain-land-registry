from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from app.models import IdentityVerification, Land, Request, LandTransferHistory, Mortgage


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


class VerifyLandTransferIdentityRegressionTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(
            username="transfer_guard_seller",
            password="TestPass123!",
            wallet="0x1111111111111111111111111111111111111111",
        )
        self.buyer = User.objects.create_user(
            username="transfer_guard_buyer",
            password="TestPass123!",
            wallet="0x2222222222222222222222222222222222222222",
        )
        self.land = Land.objects.create(
            user=self.seller,
            area=5,
            address="Transfer identity guard test property",
            price=100000,
            survey_no="TRANSFER-IDENTITY-GUARD-001",
            contract_id="0x3333333333333333333333333333333333333333",
            document=SimpleUploadedFile(
                "transfer-identity-guard.txt",
                b"Test-only document",
                content_type="text/plain",
            ),
        )
        self.transfer_request = Request.objects.create(
            sender=self.buyer,
            land=self.land,
            amount=100000,
            status=True,
            payment=True,
            offer_accept=True,
            inspector_approval=False,
        )
        self.url = reverse("verify-land-transfer")
        self.tx_hash = "0x" + ("a" * 64)
        self.client.force_login(
            self.seller,
            backend="django.contrib.auth.backends.ModelBackend",
        )

    def create_verification(self, user, role):
        now = timezone.now()
        return IdentityVerification.objects.create(
            transfer_request=self.transfer_request,
            user=user,
            role=role,
            consent_recorded_at=now,
            cnic_status="verified",
            biometric_status="verified",
            fee_status="paid",
            fee_payment_reference="TEST-TRANSFER-PAYMENT",
            identity_provider_reference="TEST-TRANSFER-PROVIDER",
            verified_at=now,
            expires_at=now + timedelta(days=1),
        )

    def assert_transfer_blocked_without_ownership_change(self, expected_role, compliance_error=None, expected_reason='identity'):
        from types import SimpleNamespace
        from app.models import BlockchainReconciliationIncident
        from app.models import BlockchainReconciliationEvent

        class FakeHash:
            def __init__(self, value):
                self.value = value

            def hex(self):
                return self.value

        class FakeContract:
            class Functions:
                def propertydetail(inner_self, land_id):
                    return SimpleNamespace(
                        call=lambda: (None, self.buyer.wallet)
                    )

            functions = Functions()

            def decode_function_input(inner_self, tx_input):
                return (
                    SimpleNamespace(fn_name="transfer"),
                    {
                        "_prodID": self.land.pk,
                        "_NewOwner": self.buyer.wallet,
                    },
                )

        class FakeEth:
            chain_id = settings.EXPECTED_CHAIN_ID

            def get_transaction(inner_self, tx_hash):
                return {
                    "from": self.seller.wallet,
                    "to": self.land.contract_id,
                    "input": "0x12345678",
                }

            def get_transaction_receipt(inner_self, tx_hash):
                return {
                    "status": 1,
                    "blockNumber": 123,
                    "transactionHash": FakeHash(self.tx_hash),
                    "blockHash": FakeHash("0x" + ("b" * 64)),
                }

            def contract(inner_self, address, abi):
                return FakeContract()

        class FakeWeb3:
            HTTPProvider = staticmethod(lambda url: object())
            is_address = staticmethod(lambda address: True)
            to_checksum_address = staticmethod(lambda address: address)

            def __init__(inner_self, provider):
                inner_self.eth = FakeEth()

            def is_connected(inner_self):
                return True


        with patch("app.views.Web3", FakeWeb3), patch(
            "app.views._final_transfer_compliance_error",
            return_value=compliance_error,
        ):
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.json()["success"])
        self.assertIn(expected_role, response.json()["error"])

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertTrue(self.land.for_sell)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

        incidents = BlockchainReconciliationIncident.objects.filter(
            transaction_hash=self.tx_hash
        )
        self.assertEqual(incidents.count(), 1)

        incident = incidents.get()
        self.assertEqual(incident.request_id, self.transfer_request.pk)
        self.assertEqual(incident.land_id, self.land.pk)
        self.assertEqual(incident.previous_owner_id, self.seller.pk)
        self.assertEqual(incident.intended_new_owner_id, self.buyer.pk)
        self.assertEqual(incident.reason_type, expected_reason)
        self.assertEqual(incident.status, "pending")
        self.assertEqual(incident.block_number, 123)
        self.assertEqual(incident.block_hash, "0x" + ("b" * 64))

        events = BlockchainReconciliationEvent.objects.filter(
            incident=incident
        )
        self.assertEqual(events.count(), 1)
        self.assertEqual(events.get().action, "created")
        self.assertEqual(events.get().new_status, "pending")

    def test_transfer_endpoint_records_compliance_incident_after_chain_success(self):
        self.assert_transfer_blocked_without_ownership_change(
            "Tax PSID is unpaid.",
            compliance_error="Tax PSID is unpaid.",
            expected_reason="compliance",
        )

    def test_final_compliance_blocks_when_tax_validation_fails(self):
        from app.views import _final_transfer_compliance_error

        with patch(
            "app.tax.validate_transfer_tax",
            return_value={"ok": False, "error": "Tax PSID is unpaid."},
        ):
            error = _final_transfer_compliance_error(
                self.transfer_request,
                self.land,
            )

        self.assertIn("Tax PSID is unpaid", error)

    def test_final_compliance_blocks_active_mortgage(self):
        from app.views import _final_transfer_compliance_error

        Mortgage.objects.create(
            land=self.land,
            bank_name="Test Bank",
            loan_amount="50000.00",
            created_by=self.seller,
        )

        with patch(
            "app.tax.validate_transfer_tax",
            return_value={"ok": True},
        ):
            error = _final_transfer_compliance_error(
                self.transfer_request,
                self.land,
            )

        self.assertIn("active mortgage", error)

    def test_final_compliance_blocks_active_court_restriction(self):
        from types import SimpleNamespace
        from app.views import _final_transfer_compliance_error

        restriction = SimpleNamespace(
            court_case=SimpleNamespace(case_number="TEST-CASE-001"),
            order_number="TEST-ORDER-001",
        )

        with patch(
            "app.tax.validate_transfer_tax",
            return_value={"ok": True},
        ), patch(
            "app.views._active_transfer_restriction_for_land",
            return_value=restriction,
        ):
            error = _final_transfer_compliance_error(
                self.transfer_request,
                self.land,
            )

        self.assertIn("active court restriction", error)
        self.assertIn("TEST-CASE-001", error)

    def test_final_compliance_allows_when_all_checks_pass(self):
        from app.views import _final_transfer_compliance_error

        with patch(
            "app.tax.validate_transfer_tax",
            return_value={"ok": True},
        ), patch(
            "app.views._active_transfer_restriction_for_land",
            return_value=None,
        ):
            error = _final_transfer_compliance_error(
                self.transfer_request,
                self.land,
            )

        self.assertIsNone(error)

    @override_settings(NADRA_ENFORCE=True)
    def test_transfer_endpoint_blocks_when_buyer_identity_is_missing(self):
        self.create_verification(self.seller, "seller")
        self.assert_transfer_blocked_without_ownership_change("buyer")

    @override_settings(NADRA_ENFORCE=True)
    def test_transfer_endpoint_blocks_when_seller_identity_is_missing(self):
        self.create_verification(self.buyer, "buyer")
        self.assert_transfer_blocked_without_ownership_change("seller")


class BlockchainReconciliationIncidentHelperTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(
            username="recon_helper_seller",
            password="TestPass123!",
            wallet="recon-helper-seller-wallet",
        )
        self.buyer = User.objects.create_user(
            username="recon_helper_buyer",
            password="TestPass123!",
            wallet="recon-helper-buyer-wallet",
        )
        self.land = Land.objects.create(
            user=self.seller,
            area=5,
            address="Reconciliation helper test property",
            price=100000,
            survey_no="RECON-HELPER-001",
            document=SimpleUploadedFile(
                "recon-helper-test.txt",
                b"Test-only document",
                content_type="text/plain",
            ),
        )
        self.transfer_request = Request.objects.create(
            sender=self.buyer,
            land=self.land,
            amount=100000,
            status=True,
            payment=True,
            offer_accept=True,
            inspector_approval=False,
        )

        self.evidence = {
            "land_request": self.transfer_request,
            "land": self.land,
            "previous_owner": self.seller,
            "intended_new_owner": self.buyer,
            "transaction_hash": "0x" + ("b" * 64),
            "contract_address": "0x" + ("c" * 40),
            "chain_id": 1337,
            "block_number": 125,
            "block_hash": "0x" + ("d" * 64),
            "previous_owner_wallet": "0x" + ("1" * 40),
            "intended_new_owner_wallet": "0x" + ("2" * 40),
            "reason_type": "compliance",
            "failure_reason": "Tax PSID is unpaid.",
        }

    def test_helper_creates_incident_and_creation_event(self):
        from app.models import (
            BlockchainReconciliationIncident,
            BlockchainReconciliationEvent,
        )
        from app.views import _record_blockchain_reconciliation_incident

        incident, created = _record_blockchain_reconciliation_incident(
            **self.evidence
        )

        self.assertTrue(created)
        self.assertEqual(
            BlockchainReconciliationIncident.objects.count(), 1
        )
        self.assertEqual(
            BlockchainReconciliationEvent.objects.count(), 1
        )

        incident.refresh_from_db()
        event = BlockchainReconciliationEvent.objects.get(
            incident=incident
        )

        self.assertEqual(incident.status, "pending")
        self.assertEqual(incident.reason_type, "compliance")
        self.assertEqual(
            incident.transaction_hash,
            self.evidence["transaction_hash"],
        )
        self.assertEqual(incident.request_id, self.transfer_request.pk)
        self.assertEqual(incident.land_id, self.land.pk)
        self.assertEqual(incident.previous_owner_id, self.seller.pk)
        self.assertEqual(incident.intended_new_owner_id, self.buyer.pk)

        self.assertEqual(event.actor_id, self.seller.pk)
        self.assertEqual(event.actor_role, "property_owner")
        self.assertEqual(event.action, "created")
        self.assertEqual(event.previous_status, "")
        self.assertEqual(event.new_status, "pending")
        self.assertEqual(event.remarks, "Tax PSID is unpaid.")

    def test_same_transaction_evidence_does_not_create_duplicate(self):
        from app.models import (
            BlockchainReconciliationIncident,
            BlockchainReconciliationEvent,
        )
        from app.views import _record_blockchain_reconciliation_incident

        first_incident, first_created = (
            _record_blockchain_reconciliation_incident(**self.evidence)
        )
        second_incident, second_created = (
            _record_blockchain_reconciliation_incident(**self.evidence)
        )

        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(first_incident.pk, second_incident.pk)
        self.assertEqual(
            BlockchainReconciliationIncident.objects.count(), 1
        )
        self.assertEqual(
            BlockchainReconciliationEvent.objects.count(), 1
        )

    def test_conflicting_evidence_for_same_transaction_is_rejected(self):
        from app.models import (
            BlockchainReconciliationIncident,
            BlockchainReconciliationEvent,
        )
        from app.views import _record_blockchain_reconciliation_incident

        incident, created = _record_blockchain_reconciliation_incident(
            **self.evidence
        )
        self.assertTrue(created)

        conflicting_evidence = dict(self.evidence)
        conflicting_evidence["chain_id"] = 9999

        with self.assertRaises(ValueError):
            _record_blockchain_reconciliation_incident(
                **conflicting_evidence
            )

        incident.refresh_from_db()

        self.assertEqual(incident.chain_id, 1337)
        self.assertEqual(
            BlockchainReconciliationIncident.objects.count(), 1
        )
        self.assertEqual(
            BlockchainReconciliationEvent.objects.count(), 1
        )


class NadraMockEndpointSecurityTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(
            username="nadra_security_seller",
            password="TestPass123!",
            wallet="nadra-security-seller-wallet",
        )
        self.buyer = User.objects.create_user(
            username="nadra_security_buyer",
            password="TestPass123!",
            wallet="nadra-security-buyer-wallet",
        )

        self.land = Land.objects.create(
            user=self.seller,
            area=5,
            address="NADRA security test property",
            price=100000,
            survey_no="NADRA-SECURITY-001",
            document=SimpleUploadedFile(
                "nadra-security.txt",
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

        self.mock_url = reverse("nadra-mock-verify")
        self.client.force_login(
            self.buyer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        # Create a consent-backed verification through the real view.
        response = self.client.post(
            reverse("identity-verification"),
            {
                "request_id": str(self.transfer_request.pk),
                "role": "buyer",
                "consent": "on",
            },
        )
        self.assertEqual(response.status_code, 302)

        self.verification = IdentityVerification.objects.get(
            transfer_request=self.transfer_request,
            user=self.buyer,
            role="buyer",
        )

    @override_settings(NADRA_MOCK_ENABLED=False)
    def test_disabled_mock_endpoint_returns_403(self):
        response = self.client.post(
            self.mock_url,
            {"verification_id": self.verification.pk},
        )
        self.assertEqual(response.status_code, 403)

        self.verification.refresh_from_db()
        self.assertEqual(self.verification.cnic_status, "pending")
        self.assertEqual(self.verification.biometric_status, "pending")

    @override_settings(NADRA_MOCK_ENABLED=True)
    def test_enabled_mock_endpoint_simulates_verification(self):
        response = self.client.post(
            self.mock_url,
            {"verification_id": self.verification.pk},
        )

        self.assertEqual(response.status_code, 302)

        self.verification.refresh_from_db()
        self.assertEqual(self.verification.cnic_status, "verified")
        self.assertEqual(self.verification.biometric_status, "verified")
        self.assertIsNotNone(self.verification.verified_at)

        # Simulation must never create official provider evidence.
        self.assertFalse(self.verification.identity_provider_reference)
        self.assertFalse(self.verification.fee_payment_reference)

    @override_settings(NADRA_MOCK_ENABLED=True)
    def test_mock_endpoint_rejects_get(self):
        response = self.client.get(self.mock_url)
        self.assertEqual(response.status_code, 405)

    @override_settings(NADRA_MOCK_ENABLED=True)
    def test_mock_endpoint_rejects_missing_consent(self):
        self.verification.consent_recorded_at = None
        self.verification.save(update_fields=["consent_recorded_at"])

        response = self.client.post(
            self.mock_url,
            {"verification_id": self.verification.pk},
        )

        self.assertEqual(response.status_code, 302)

        self.verification.refresh_from_db()
        self.assertEqual(self.verification.cnic_status, "pending")
        self.assertEqual(self.verification.biometric_status, "pending")

    @override_settings(NADRA_MOCK_ENABLED=True)
    def test_mock_endpoint_cannot_access_another_users_record(self):
        response = self.client.post(
            self.mock_url,
            {"verification_id": self.verification.pk},
        )

        self.assertEqual(response.status_code, 302)

        self.client.force_login(
            self.seller,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            self.mock_url,
            {"verification_id": self.verification.pk},
        )

        self.assertEqual(response.status_code, 404)

    def test_mock_endpoint_rejects_unauthenticated_user(self):
        anonymous_client = Client()
        response = anonymous_client.post(
            self.mock_url,
            {"verification_id": self.verification.pk},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

        self.verification.refresh_from_db()
        self.assertEqual(self.verification.cnic_status, "pending")
        self.assertEqual(self.verification.biometric_status, "pending")

    @override_settings(NADRA_MOCK_ENABLED=True)
    def test_mock_endpoint_rejects_post_without_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(
            self.buyer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = csrf_client.post(
            self.mock_url,
            {"verification_id": self.verification.pk},
        )

        self.assertEqual(response.status_code, 403)

        self.verification.refresh_from_db()
        self.assertEqual(self.verification.cnic_status, "pending")
        self.assertEqual(self.verification.biometric_status, "pending")
