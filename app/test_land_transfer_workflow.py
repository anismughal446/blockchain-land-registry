from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import (
    User,
    Land,
    Request,
    LandTransferHistory,
    FbrClearance,
    FbrClearanceAuditLog,
    AdministrativeArea,
    OfficialLandRecord,
    OfficialLandRecordAuditLog,
)


class SuccessfulLandTransferWorkflowTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user(
            username="workflow_transfer_seller",
            password="TestPass123!",
            wallet="0x1111111111111111111111111111111111111111",
        )
        self.buyer = User.objects.create_user(
            username="workflow_transfer_buyer",
            password="TestPass123!",
            wallet="0x2222222222222222222222222222222222222222",
        )

        self.land = Land.objects.create(
            user=self.seller,
            area=5,
            address="Successful transfer workflow test property",
            price=100000,
            survey_no="TRANSFER-WORKFLOW-SUCCESS-001",
            contract_id="0x3333333333333333333333333333333333333333",
            document=SimpleUploadedFile(
                "transfer-workflow-test.txt",
                b"Test-only property document",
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

        # Another request should be rejected after successful transfer.
        self.other_buyer = User.objects.create_user(
            username="workflow_transfer_other_buyer",
            password="TestPass123!",
            wallet="0x4444444444444444444444444444444444444444",
        )
        self.other_request = Request.objects.create(
            sender=self.other_buyer,
            land=self.land,
            amount=95000,
            status=True,
            payment=False,
            offer_accept=False,
            inspector_approval=False,
            offer_reject=False,
        )

        self.clearance = FbrClearance.objects.create(
            land=self.land,
            status="clear",
            dues_amount="0.00",
            remarks="Clear before ownership transfer",
            reviewed_by=self.seller,
            reviewed_at=timezone.now(),
        )

        self.tx_hash = "0x" + ("a" * 64)
        self.block_hash = "0x" + ("b" * 64)
        self.url = reverse("verify-land-transfer")

        self.client.force_login(
            self.seller,
            backend="django.contrib.auth.backends.ModelBackend",
        )

    def build_fake_web3(self):
        seller_wallet = self.seller.wallet
        buyer_wallet = self.buyer.wallet
        contract_address = self.land.contract_id
        land_id = self.land.pk
        tx_hash = self.tx_hash
        block_hash = self.block_hash

        class FakeHash:
            def __init__(self, value):
                self.value = value

            def hex(self):
                return self.value

        class FakeContract:
            class Functions:
                def propertydetail(inner_self, requested_land_id):
                    return SimpleNamespace(
                        call=lambda: (None, buyer_wallet)
                    )

            functions = Functions()

            def decode_function_input(inner_self, tx_input):
                return (
                    SimpleNamespace(fn_name="transfer"),
                    {
                        "_prodID": land_id,
                        "_NewOwner": buyer_wallet,
                    },
                )

        class FakeEth:
            chain_id = settings.EXPECTED_CHAIN_ID

            def get_transaction(inner_self, requested_tx_hash):
                return {
                    "from": seller_wallet,
                    "to": contract_address,
                    "input": "0x12345678",
                }

            def get_transaction_receipt(inner_self, requested_tx_hash):
                return {
                    "status": 1,
                    "blockNumber": 123,
                    "transactionHash": FakeHash(tx_hash),
                    "blockHash": FakeHash(block_hash),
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

        return FakeWeb3

    def test_successful_transfer_updates_owner_history_and_fbr_audit(self):
        official_area = AdministrativeArea.objects.create(
            name="Successful Transfer District",
            area_type="district",
            is_active=True,
            code="STD1",
        )
        official_record = OfficialLandRecord.objects.create(
            land=self.land,
            administrative_area=official_area,
            official_record_no="OLR-SUCCESSFUL-TRANSFER-001",
            status="active",
            government_verified=True,
            source_reference="Successful Transfer Revenue Register",
        )

        fake_web3 = self.build_fake_web3()

        with patch("app.views.Web3", fake_web3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
        ):
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["tx_hash"], self.tx_hash)

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()
        self.other_request.refresh_from_db()

        # Django ownership must now match the verified blockchain buyer.
        self.assertEqual(self.land.user_id, self.buyer.pk)
        self.assertFalse(self.land.for_sell)

        # The linked verified official record must follow the completed transfer.
        official_record.refresh_from_db()
        self.assertEqual(official_record.status, "transferred")

        official_audit = OfficialLandRecordAuditLog.objects.get(
            record=official_record,
            action="status_changed",
        )
        self.assertEqual(official_audit.previous_status, "active")
        self.assertEqual(official_audit.new_status, "transferred")
        self.assertEqual(official_audit.performed_by_id, self.seller.pk)
        self.assertEqual(
            official_audit.source_reference,
            official_record.source_reference,
        )
        self.assertIn(self.tx_hash, official_audit.reason)

        # The completed request must retain the verified transaction hash.
        self.assertTrue(self.transfer_request.inspector_approval)
        self.assertEqual(
            self.transfer_request.transfer_tx_hash,
            self.tx_hash,
        )

        # Exactly one ownership history record must be created.
        history = LandTransferHistory.objects.get(
            transaction_hash=self.tx_hash
        )
        self.assertEqual(history.land_id, self.land.pk)
        self.assertEqual(history.previous_owner_id, self.seller.pk)
        self.assertEqual(history.new_owner_id, self.buyer.pk)
        self.assertEqual(
            history.contract_address,
            self.land.contract_id,
        )

        # Other unfinished requests for this land must be rejected.
        self.assertTrue(self.other_request.offer_reject)
        self.assertTrue(self.other_request.status)

        # The old FBR clearance must be reset after ownership transfer.
        self.assertFalse(
            FbrClearance.objects.filter(land=self.land).exists()
        )

        # Its previous state must remain in the immutable audit history.
        reset_audit = FbrClearanceAuditLog.objects.get(
            land=self.land,
            action="reset_after_transfer",
        )
        self.assertEqual(reset_audit.previous_status, "clear")
        self.assertEqual(reset_audit.new_status, "")
        self.assertEqual(reset_audit.previous_dues_amount, 0)
        self.assertEqual(
            reset_audit.previous_reviewed_by_username,
            self.seller.username,
        )
        self.assertIn("automatically reset", reset_audit.reason.lower())

    def test_blocked_official_record_creates_reconciliation_incident(self):
        from app.models import (
            BlockchainReconciliationIncident,
            BlockchainReconciliationEvent,
        )
        from app.views import _final_transfer_compliance_error

        official_area = AdministrativeArea.objects.create(
            name="Reconciliation Transfer District",
            area_type="district",
            is_active=True,
            code="RTD1",
        )
        official_record = OfficialLandRecord.objects.create(
            land=self.land,
            administrative_area=official_area,
            official_record_no="OLR-RECONCILIATION-TRANSFER-001",
            status="active",
            government_verified=True,
            source_reference="Reconciliation Test Revenue Register",
        )

        fake_web3 = self.build_fake_web3()

        def block_record_before_final_compliance(land_request, land):
            # Simulate a status change after blockchain execution but
            # before Django performs its final compliance validation.
            official_record.status = "blocked"
            official_record.save(
                update_fields=["status", "updated_at"]
            )

            # Run the real compliance helper, not a mocked success.
            return _final_transfer_compliance_error(
                land_request,
                land,
            )

        with patch("app.views.Web3", fake_web3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            side_effect=block_record_before_final_compliance,
        ), patch(
            "app.tax.validate_transfer_tax",
            return_value={"ok": True},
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
        self.assertIn(
            "authorized manual reconciliation is required",
            response.json()["error"].lower(),
        )
        self.assertIn(
            "no longer active",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()
        official_record.refresh_from_db()

        # Django ownership and request completion must not be finalized.
        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)

        # The official record must remain blocked, not transferred.
        self.assertEqual(official_record.status, "blocked")

        # No normal ownership history may be created.
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

        # Verified blockchain evidence must be preserved for reconciliation.
        incident = BlockchainReconciliationIncident.objects.get(
            transaction_hash=self.tx_hash
        )
        self.assertEqual(incident.request_id, self.transfer_request.pk)
        self.assertEqual(incident.land_id, self.land.pk)
        self.assertEqual(incident.previous_owner_id, self.seller.pk)
        self.assertEqual(incident.intended_new_owner_id, self.buyer.pk)
        self.assertEqual(incident.reason_type, "compliance")
        self.assertEqual(incident.status, "pending")
        self.assertEqual(incident.chain_id, settings.EXPECTED_CHAIN_ID)
        self.assertEqual(incident.block_number, 123)
        self.assertEqual(incident.block_hash, self.block_hash)
        self.assertIn("no longer active", incident.failure_reason.lower())

        event = BlockchainReconciliationEvent.objects.get(
            incident=incident
        )
        self.assertEqual(event.actor_id, self.seller.pk)
        self.assertEqual(event.actor_role, "property_owner")
        self.assertEqual(event.action, "created")
        self.assertEqual(event.new_status, "pending")
        self.assertEqual(event.reference, self.tx_hash)


    def test_replayed_transaction_is_rejected_without_ownership_change(self):
        # Simulate a transaction that has already been processed.
        existing_history = LandTransferHistory.objects.create(
            land=self.land,
            previous_owner=self.seller,
            new_owner=self.buyer,
            transaction_hash=self.tx_hash,
            contract_address=self.land.contract_id,
        )

        fake_web3 = self.build_fake_web3()

        with patch("app.views.Web3", fake_web3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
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
        self.assertIn(
            "already been processed",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        # Replay must not change Django ownership or complete the request.
        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)

        # The original history must remain the only history for this hash.
        self.assertEqual(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).count(),
            1,
        )
        self.assertEqual(
            LandTransferHistory.objects.get(
                transaction_hash=self.tx_hash
            ).pk,
            existing_history.pk,
        )

    def test_second_completed_transfer_for_same_land_is_rejected(self):
        # Simulate another request that has already completed this land transfer.
        self.other_request.inspector_approval = True
        self.other_request.transfer_tx_hash = "0x" + ("c" * 64)
        self.other_request.save(
            update_fields=["inspector_approval", "transfer_tx_hash"]
        )

        fake_web3 = self.build_fake_web3()

        with patch("app.views.Web3", fake_web3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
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
        self.assertIn(
            "transfer has already been completed",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        # The second request must not change the current Django owner.
        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)

        # No new ownership history should be created.
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_transfer_rejects_missing_request_id(self):
        with patch("app.views.Web3") as mock_web3:
            response = self.client.post(
                self.url,
                {"tx_hash": self.tx_hash},
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn("request id is required", response.json()["error"].lower())
        mock_web3.assert_not_called()

    def test_transfer_rejects_missing_transaction_hash(self):
        with patch("app.views.Web3") as mock_web3:
            response = self.client.post(
                self.url,
                {"request_id": str(self.transfer_request.pk)},
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "transaction hash is required",
            response.json()["error"].lower(),
        )
        mock_web3.assert_not_called()

    def test_transfer_rejects_invalid_transaction_hash(self):
        invalid_hashes = [
            "not-a-transaction-hash",
            "0x1234",
            "0x" + ("g" * 64),
            "a" + ("1" * 65),
        ]

        for invalid_hash in invalid_hashes:
            with self.subTest(tx_hash=invalid_hash):
                with patch("app.views.Web3") as mock_web3:
                    response = self.client.post(
                        self.url,
                        {
                            "request_id": str(self.transfer_request.pk),
                            "tx_hash": invalid_hash,
                        },
                    )

                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.json()["success"])
                self.assertIn(
                    "invalid transaction hash format",
                    response.json()["error"].lower(),
                )
                mock_web3.assert_not_called()

    def test_transfer_rejects_non_post_method(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)
        self.assertFalse(response.json()["success"])
        self.assertIn("post request required", response.json()["error"].lower())

    def test_buyer_cannot_finalize_sellers_transfer_request(self):
        # Authenticate as the buyer instead of the current land owner.
        self.client.force_login(
            self.buyer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        with patch("app.views.Web3") as mock_web3:
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "transfer request not found",
            response.json()["error"].lower(),
        )
        mock_web3.assert_not_called()

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)

        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_unrelated_user_cannot_finalize_transfer_request(self):
        outsider = User.objects.create_user(
            username="workflow_transfer_outsider",
            password="TestPass123!",
            wallet="0x5555555555555555555555555555555555555555",
        )

        self.client.force_login(
            outsider,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        with patch("app.views.Web3") as mock_web3:
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "transfer request not found",
            response.json()["error"].lower(),
        )
        mock_web3.assert_not_called()

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_transfer_rejected_when_ganache_connection_is_unavailable(self):
        fake_web3 = self.build_fake_web3()

        with patch("app.views.Web3", fake_web3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
        ):
            with patch.object(
                fake_web3,
                "is_connected",
                return_value=False,
            ):
                response = self.client.post(
                    self.url,
                    {
                        "request_id": str(self.transfer_request.pk),
                        "tx_hash": self.tx_hash,
                    },
                )

        self.assertEqual(response.status_code, 500)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "cannot connect to ganache",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_transfer_rejected_on_unexpected_blockchain_network(self):
        fake_web3 = self.build_fake_web3()

        class WrongChainWeb3(fake_web3):
            def __init__(self, provider):
                super().__init__(provider)
                self.eth.chain_id = settings.EXPECTED_CHAIN_ID + 1

        with patch("app.views.Web3", WrongChainWeb3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
        ):
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "unexpected blockchain network",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_transfer_rejected_when_transaction_sender_is_not_land_owner(self):
        fake_web3 = self.build_fake_web3()
        other_wallet = "0x5555555555555555555555555555555555555555"

        class WrongSenderWeb3(fake_web3):
            def __init__(self, provider):
                super().__init__(provider)
                original_get_transaction = self.eth.get_transaction

                def get_transaction(requested_tx_hash):
                    transaction = original_get_transaction(requested_tx_hash)
                    transaction["from"] = other_wallet
                    return transaction

                self.eth.get_transaction = get_transaction

        with patch("app.views.Web3", WrongSenderWeb3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
        ):
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "transaction sender does not match current land owner",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_transfer_rejected_when_transaction_targets_wrong_contract(self):
        fake_web3 = self.build_fake_web3()
        other_contract = "0x6666666666666666666666666666666666666666"

        class WrongContractWeb3(fake_web3):
            def __init__(self, provider):
                super().__init__(provider)
                original_get_transaction = self.eth.get_transaction

                def get_transaction(requested_tx_hash):
                    transaction = original_get_transaction(requested_tx_hash)
                    transaction["to"] = other_contract
                    return transaction

                self.eth.get_transaction = get_transaction

        with patch("app.views.Web3", WrongContractWeb3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
        ):
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "transaction was not sent to the land registry contract",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_transfer_rejected_for_unauthorized_contract_function(self):
        fake_web3 = self.build_fake_web3()

        class InvalidFunctionWeb3(fake_web3):
            def __init__(self, provider):
                super().__init__(provider)
                original_contract = self.eth.contract

                def contract(address, abi):
                    instance = original_contract(address, abi)
                    original_decode = instance.decode_function_input

                    def decode_function_input(tx_input):
                        function, decoded = original_decode(tx_input)
                        function.fn_name = "approve"
                        return function, decoded

                    instance.decode_function_input = decode_function_input
                    return instance

                self.eth.contract = contract

        with patch("app.views.Web3", InvalidFunctionWeb3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
        ):
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "transaction is not a land transfer transaction",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )

    def test_transfer_rejected_when_blockchain_land_id_does_not_match(self):
        fake_web3 = self.build_fake_web3()
        wrong_land_id = self.land.pk + 999

        class WrongLandIdWeb3(fake_web3):
            def __init__(self, provider):
                super().__init__(provider)
                original_contract = self.eth.contract

                def contract(address, abi):
                    instance = original_contract(address, abi)
                    original_decode = instance.decode_function_input

                    def decode_function_input(tx_input):
                        function, decoded = original_decode(tx_input)
                        decoded["_prodID"] = wrong_land_id
                        return function, decoded

                    instance.decode_function_input = decode_function_input
                    return instance

                self.eth.contract = contract

        with patch("app.views.Web3", WrongLandIdWeb3), patch(
            "app.nadra_mock.identity_missing",
            return_value=None,
        ), patch(
            "app.views._final_transfer_compliance_error",
            return_value=None,
        ):
            response = self.client.post(
                self.url,
                {
                    "request_id": str(self.transfer_request.pk),
                    "tx_hash": self.tx_hash,
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])
        self.assertIn(
            "blockchain land id does not match",
            response.json()["error"].lower(),
        )

        self.land.refresh_from_db()
        self.transfer_request.refresh_from_db()

        self.assertEqual(self.land.user_id, self.seller.pk)
        self.assertFalse(self.transfer_request.inspector_approval)
        self.assertFalse(self.transfer_request.transfer_tx_hash)
        self.assertFalse(
            LandTransferHistory.objects.filter(
                transaction_hash=self.tx_hash
            ).exists()
        )
